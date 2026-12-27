# SPDX-FileCopyrightText: 2026-present SPDX contributors
# SPDX-FileType: SOURCE
# SPDX-License-Identifier: Apache-2.0

"""Checker whose requirements and verdict come from a declarative spec."""

from __future__ import annotations

import inspect
from typing import TYPE_CHECKING, get_args

from spdx_tools.spdx.validation.validation_message import (
    ValidationContext,
    ValidationMessage,
)

from .base_checker import _COMPONENT_ELEMENT_ATTRS, BaseChecker
from .constants import DEFAULT_SBOM_SPEC
from .model import COMPONENT_ELEMENT_IDS, Finding, RuleResult, SbomResult
from .probes import CheckerProtocol, lookup
from .registry import get_spec
from .sbom_view import SbomView, combine_results
from .spec import Provision, Spec, SpecRule

if TYPE_CHECKING:
    from collections.abc import Iterable
    from typing import Any

_UNPARSED = Finding(component_id="document", note="The SBOM could not be parsed.")
_NOT_EVALUATED = Finding(
    component_id="document",
    note="No component is reachable from the SBOM root, so none was evaluated.",
)

#: How many SBOMs a conformance message lists.
_MAX_LISTED_SBOMS = 5


def _element_id(rule: SpecRule) -> str:
    """
    Get the element that a rule checks.

    Args:
        rule: The rule.

    Returns:
        str: The element id that the rule's probe reads, or the rule's own
            ``element_id`` if the probe does not take an ``attribute``.
    """
    attribute = rule.probe.params.get("attribute") if rule.probe else None
    return str(attribute or rule.element_id)


def _rule_results_json(results: dict[str, RuleResult]) -> list[dict[str, Any]]:
    """
    Convert rule results to JSON types.

    Args:
        results: Rule id to its result.

    Returns:
        list[dict[str, Any]]: The results, in the same order.
    """
    return [
        {
            "id": result.rule_id,
            "outcome": result.outcome,
            "findings": [
                {"id": f.component_id, "name": f.component_name, "note": f.note}
                for f in result.findings
            ],
        }
        for result in results.values()
    ]


# pylint: disable=too-many-instance-attributes
class RuleBasedChecker(BaseChecker):
    """
    Checker that evaluates the rules of a :class:`~.spec.Spec`.

    Each active rule at or below the chosen maturity level is evaluated once,
    by its probe, when the checker is created. Only rules with the
    ``requirement`` provision affect the verdict; the others are only reported.
    A spec without such a rule accepts every valid, complete document.

    The text and HTML reports are made for the registered standards only;
    for another spec, use the JSON report or the attributes of the checker.
    """

    #: Element ids in the order their rules are reported; rules of other
    #: elements follow, in spec order. Empty: spec order.
    _ELEMENT_ORDER: tuple[str, ...] = ()

    def __init__(  # pylint: disable=too-many-arguments,too-many-positional-arguments
        self,
        file: str,
        validate: bool = True,
        compliance: str | Spec = "",
        sbom_spec: str = DEFAULT_SBOM_SPEC,
        maturity: int | str = 0,
    ) -> None:
        """
        Initialize the rule-based checker.

        Args:
            file: The name of the file to be checked.
            validate: Whether to validate the file.
            compliance: The id of a registered spec, or a spec to use as is.
            sbom_spec: The SBOM specification to be used.
            maturity: The ordinal or the id of the highest maturity level to
                check; 0 is the baseline.

        Raises:
            ValueError: If ``compliance`` is empty or not a registered spec id,
                if ``sbom_spec`` is not supported, if two rules of the spec
                have the same id, if the spec does not have the maturity
                level, or if the checker cannot evaluate an active rule of
                the spec.
        """
        if not compliance:
            raise ValueError("No compliance standard given; use a spec id or a Spec.")
        self._spec = (
            compliance if isinstance(compliance, Spec) else get_spec(compliance)
        )
        self._check_rule_ids()
        self._maturity = self._spec.resolve_maturity(maturity)
        # BaseChecker.__init__ reads MIN_ELEMENTS to list the components
        # that miss information; a subclass may set its own baseline list,
        # also an empty one.
        baseline = self.MIN_ELEMENTS
        if baseline is BaseChecker.MIN_ELEMENTS:
            baseline = self._min_elements(0)
        self.MIN_ELEMENTS = list(  # pylint: disable=invalid-name
            dict.fromkeys([*baseline, *self._min_elements(1)])
        )

        super().__init__(
            file=file, validate=validate, compliance=self._spec.id, sbom_spec=sbom_spec
        )

        self._rule_results = self._evaluate_rules(self)
        self._sbom_results: dict[str, SbomResult] = {}
        self._check_sboms()
        self.compliant = bool(self.doc) and self.check_compliance()
        self._report_sboms_concerned()
        self._report_empty_maturity_levels()
        self._report_uncovered_sbom_spec()
        self._sort_components_by_provision()
        rows = [
            rule
            for rule in self._reported_rules()
            if self._result_of(rule).outcome != "not-applicable"
        ]
        self.table_elements = [
            (
                rule.competency_question or self._spec.rule_id(rule),
                self._result_of(rule).outcome == "present",
            )
            for rule in rows
        ]
        self._advisory_rows = frozenset(
            i for i, rule in enumerate(rows) if rule.provision == "recommendation"
        )

    @property
    def spec(self) -> Spec:
        """The spec that the checker evaluates."""
        return self._spec

    @property
    def maturity(self) -> int:
        """The ordinal of the highest maturity level that the checker evaluates."""
        return self._maturity

    def rule_results(self) -> dict[str, RuleResult]:
        """
        Retrieve the result of every rule of the spec.

        Returns:
            dict[str, RuleResult]: Rule id to its result, in spec order. A
                ``missing`` rule has at least one finding. If the document has
                several SBOMs, a rule that is ``missing`` for one of them is
                ``missing`` here too.
        """
        return dict(self._rule_results)

    def sbom_results(self) -> dict[str, SbomResult]:
        """
        Retrieve the results of each SBOM of a document with several.

        Returns:
            dict[str, SbomResult]: SPDX ID of each SBOM in the ``rootElement``
                of an SPDX 3 document to its results, in that order; empty if
                there are fewer than two.
        """
        return dict(self._sbom_results)

    def rule_findings(self) -> dict[str, list[Finding]]:
        """
        Retrieve the findings of each evaluated rule.

        Returns:
            dict[str, list[Finding]]: Rule id to its findings, in spec order;
                an empty list if the rule passes. Rules that are
                ``not-applicable``, ``out-of-scope`` or ``not-checked`` are
                left out.
        """
        return {
            rule_id: list(result.findings)
            for rule_id, result in self._rule_results.items()
            if result.outcome in ("present", "missing")
        }

    def output_json(self) -> dict[str, Any]:
        """
        Create a JSON-serializable result dict.

        Returns:
            dict[str, Any]: The report of :class:`BaseChecker`, plus
                ``ruleResults``: the result of every rule, in spec order, and
                ``maturityLevel`` if the checker evaluates a level above the
                baseline. If the document has several SBOMs, ``sbomMinReport``
                has the results of each.
        """
        level = {"maturityLevel": self._maturity} if self._maturity else {}
        report = {
            **super().output_json(),
            **level,
            "ruleResults": _rule_results_json(self._rule_results),
        }
        if self._sbom_results:
            for rule in self._spec.rules:
                # An SBOM with no component has none to list, so set it here
                provided = report.get(rule.json_key or "")
                missing = self._result_of(rule).outcome == "missing"
                if missing and isinstance(provided, dict):
                    provided["allProvided"] = False
            report["sbomMinReport"] = [
                {
                    "sbomId": sbom_id,
                    "conformantReport": [
                        {
                            "complianceStandard": self.compliance_standard,
                            "isConformant": sbom.compliant,
                            "ruleResults": _rule_results_json(sbom.rule_results),
                        }
                    ],
                }
                for sbom_id, sbom in self._sbom_results.items()
            ]
        return report

    def check_compliance(self) -> bool:
        """
        Check overall compliance with the spec.

        Returns:
            bool: True if the document was parsed and is valid, every element
                it refers to is defined, the spec covers its SBOM
                specification, and no blocking rule is ``missing``, for the
                document as a whole or for one of its SBOMs.
        """
        return self._complies(self._rule_results)

    def _complies(self, results: dict[str, RuleResult]) -> bool:
        """
        Check the compliance of the document, or of one of its SBOMs.

        Args:
            results: Rule id to the result for the document or the SBOM.

        Returns:
            bool: True if the document has no problem that fails every SBOM in
                it, and no blocking rule is ``missing``.
        """
        return (
            bool(self.doc)
            and not self.validation_messages
            and self._all_referenced_elements_defined()
            and self._spec.covers_sbom_spec(self.sbom_spec)
            and all(
                results[self._spec.rule_id(rule)].outcome != "missing"
                for rule in self._spec.blocking_rules(self._maturity)
            )
        )

    def _check_sboms(self) -> None:
        """Check each SBOM of a document with several, and combine the results."""
        contents = self.adapter.get_sboms()
        if not contents:
            return
        sboms = {c.sbom_id: self._evaluate_rules(SbomView(self, c)) for c in contents}
        self._sbom_results = {
            sbom_id: SbomResult(compliant=self._complies(results), rule_results=results)
            for sbom_id, results in sboms.items()
        }
        self._rule_results = combine_results(self._rule_results, sboms)
        self._has_dependency_relationship = all(
            c.has_dependency_relationship for c in contents
        )
        self.dependency_relationships = self.check_dependency_relationships()
        if not all(c.has_sbom_type for c in contents):
            self.sbom_gen_context = []

    def _evaluate_rules(
        self, sbom: RuleBasedChecker | SbomView
    ) -> dict[str, RuleResult]:
        """
        Evaluate every rule of the spec.

        Args:
            sbom: One SBOM of the document, or this checker for the document.

        Returns:
            dict[str, RuleResult]: Rule id to its result, in spec order.
        """
        results = (self._result(rule, sbom) for rule in self._spec.rules)
        return {result.rule_id: result for result in results}

    def _maturity_label(self) -> str:
        """
        Get the maturity level to state in the text and HTML reports.

        Returns:
            str: The ordinal and id of the level; empty at the baseline.
        """
        if not self._maturity:
            return ""
        return f"{self._maturity} ({self._spec.maturity(self._maturity).id})"

    def _sort_components_by_provision(self) -> None:
        """
        Tell components without required information from the others.

        Information is required if a rule with the ``requirement`` provision is
        about it. That of the other rules leaves ``all_components_without_info``
        for ``components_without_advisory_info`` if a rule recommends it, and is
        in neither list if the rules only permit it.
        """
        names = {
            provision: set(
                self._element_names(
                    rule
                    for rule in self._reported_rules()
                    if rule.provision == provision
                )
            )
            for provision in get_args(Provision)
        }
        recommended = names["recommendation"] - names["requirement"]
        permitted = names["permission"] - names["requirement"]
        entries = self.all_components_without_info
        self.all_components_without_info = [
            entry for entry in entries if entry[0] not in recommended | permitted
        ]
        self.components_without_advisory_info = [
            entry for entry in entries if entry[0] in recommended
        ]

    def _check_rule_ids(self) -> None:
        """
        Check that every rule of the spec has its own id.

        Raises:
            ValueError: If a rule id cannot be composed, or two rules share one.
        """
        try:
            ids = [self._spec.rule_id(rule) for rule in self._spec.rules]
        except KeyError as err:
            raise ValueError(f"Spec {self._spec.id!r}: {err.args[0]}") from err
        duplicates = sorted({rule_id for rule_id in ids if ids.count(rule_id) > 1})
        if duplicates:
            raise ValueError(
                f"Spec {self._spec.id!r}: duplicate rule ids: {', '.join(duplicates)}"
            )

    def _report_sboms_concerned(self) -> None:
        """
        Say which SBOMs of a document with several have a problem as a whole.

        Such as no component, or no dependency relationship: unlike a component
        without information, the text and HTML reports list it nowhere else.
        """
        concerned: dict[str, dict[str, None]] = {}
        required = set()
        for rule in self._reported_rules():
            for finding in self._result_of(rule).findings:
                if finding.component_id in self._sbom_results:
                    text = finding.note or rule.warning or rule.element_id
                    concerned.setdefault(text, {})[finding.component_id] = None
                    if rule.provision == "requirement":
                        required.add(text)
        for text, sbom_ids in concerned.items():
            listed = ", ".join(list(sbom_ids)[:_MAX_LISTED_SBOMS])
            more = len(sbom_ids) - _MAX_LISTED_SBOMS
            self._conformance_messages.append(
                ValidationMessage(
                    f"{'' if text in required else 'Advisory: '}{text} "
                    f"SBOM: {listed}{f' and {more} more' if more > 0 else ''}",
                    ValidationContext(),
                )
            )

    def _report_uncovered_sbom_spec(self) -> None:
        """
        Say why an SBOM in a specification the spec does not cover fails.

        No rule applies to it, so no missing information is listed either.
        """
        if self._spec.covers_sbom_spec(self.sbom_spec):
            return
        self.all_components_without_info = []
        self._conformance_messages.append(
            ValidationMessage(
                f"Compliance standard {self._spec.id!r} can only be checked on "
                f"{', '.join(self._spec.sbom_specs)} SBOMs; this SBOM is "
                f"{self.sbom_spec}.",
                ValidationContext(),
            )
        )

    def _report_empty_maturity_levels(self) -> None:
        """
        Add an advisory message if the chosen level adds no rule.

        The result is then that of the highest level below it that has a rule.
        """
        levels = [rule.maturity for rule in self._spec.active_rules(self._maturity)]
        highest = max(levels, default=0)
        if highest >= self._maturity:
            return
        self._conformance_messages.append(
            ValidationMessage(
                f"Advisory: no rule of {self._spec.id!r} is checked above maturity "
                f"level {highest}, so the result at level {self._maturity} is "
                f"that of level {highest}.",
                ValidationContext(),
            )
        )

    def _min_elements(self, lowest: int) -> list[str]:
        """
        Get the ``MIN_ELEMENTS`` names of the evaluated component rules.

        Args:
            lowest: The lowest maturity level of the rules to include.

        Returns:
            list[str]: Keys of ``_COMPONENTS_WITHOUT_INFO``, in spec order.
        """
        return self._element_names(
            rule for rule in self._reported_rules() if rule.maturity >= lowest
        )

    def _element_names(self, rules: Iterable[SpecRule]) -> list[str]:
        """
        Get the ``MIN_ELEMENTS`` names of the elements of some rules.

        Args:
            rules: Rules of the spec.

        Returns:
            list[str]: Keys of ``_COMPONENTS_WITHOUT_INFO``, in rule order.
        """
        names = {
            attr: name for name, (attr, _) in self._COMPONENTS_WITHOUT_INFO.items()
        }
        attrs = (_COMPONENT_ELEMENT_ATTRS.get(_element_id(rule), "") for rule in rules)
        return list(dict.fromkeys(names[attr] for attr in attrs if attr in names))

    def _reported_rules(self) -> list[SpecRule]:
        """
        Get the evaluated rules in the order they are reported.

        Returns:
            list[SpecRule]: The rules of ``_ELEMENT_ORDER`` elements, in that
                order, then the other rules; spec order within each.
        """
        position = {element: i for i, element in enumerate(self._ELEMENT_ORDER)}
        return sorted(
            self._spec.active_rules(self._maturity),
            key=lambda rule: position.get(_element_id(rule), len(position)),
        )

    def _evaluate(self, rule: SpecRule, sbom: CheckerProtocol) -> list[Finding]:
        """
        Run the probe of a rule.

        Args:
            rule: An active rule of the spec.
            sbom: What the probe reads.

        Returns:
            list[Finding]: What the probe found; empty if nothing is missing.

        Raises:
            ValueError: If the rule has no registered probe, the probe does
                not take the rule's parameters, or the checker does not
                evaluate the rule's element.
        """
        where = f"Spec {self._spec.id!r}, rule {self._spec.rule_id(rule)}"
        if rule.probe is None:
            raise ValueError(f"{where}: active rule has no probe")
        try:
            probe = lookup(rule.probe.name)
        except KeyError as err:
            raise ValueError(f"{where}: {err.args[0]}") from err
        try:
            inspect.signature(probe).bind(sbom, **rule.probe.params)
        except TypeError as err:
            raise ValueError(
                f"{where}: probe {rule.probe.name!r} does not take the "
                f"parameters {sorted(rule.probe.params)}"
            ) from err
        try:
            return list(probe(sbom, **rule.probe.params))
        except ValueError as err:
            raise ValueError(f"{where}: {err}") from err

    def _result(self, rule: SpecRule, sbom: RuleBasedChecker | SbomView) -> RuleResult:
        """
        Evaluate a rule, if it is in scope and applies to the SBOM.

        Args:
            rule: A rule of the spec.
            sbom: One SBOM of the document, or this checker for the document.

        Returns:
            RuleResult: The outcome of the rule, with findings if ``missing``.

        Raises:
            ValueError: If the checker cannot evaluate the rule.
        """
        rule_id = self._spec.rule_id(rule)
        if rule.status != "active":
            return RuleResult(rule_id=rule_id, outcome="not-checked")
        if rule.maturity > self._maturity:
            return RuleResult(rule_id=rule_id, outcome="out-of-scope")
        covered = self._spec.covers_sbom_spec(self.sbom_spec)
        findings = tuple(self._evaluate(rule, sbom)) if covered else ()
        if not self.doc:
            findings = (_UNPARSED,)
        elif not covered:
            return RuleResult(rule_id=rule_id, outcome="not-applicable")
        elif (
            _element_id(rule) in COMPONENT_ELEMENT_IDS and not sbom.components_evaluated
        ):
            findings = (_NOT_EVALUATED,)
        return RuleResult(
            rule_id=rule_id,
            outcome="missing" if findings else "present",
            findings=findings,
        )

    def _result_of(self, rule: SpecRule) -> RuleResult:
        """
        Look up the result of a rule.

        Args:
            rule: A rule of the spec.

        Returns:
            RuleResult: The result computed when the checker was created.
        """
        return self._rule_results[self._spec.rule_id(rule)]
