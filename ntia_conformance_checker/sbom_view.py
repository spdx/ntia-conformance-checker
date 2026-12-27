# SPDX-FileCopyrightText: 2026-present SPDX contributors
# SPDX-FileType: SOURCE
# SPDX-License-Identifier: Apache-2.0

"""One SBOM at a time of a document with several, for the rule probes."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from .model import Finding, RuleResult

if TYPE_CHECKING:
    from collections.abc import Mapping

    from .adapters.adapter_interface import SbomContent
    from .base_checker import BaseChecker


class SbomView:
    """
    One SBOM of a checked document.

    It has the accessors that rule probes read
    (:class:`~ntia_conformance_checker.probes.CheckerProtocol`), so a rule is
    evaluated on it as on a document with one SBOM. The author, timestamp and
    specification version are those of the document.
    """

    def __init__(self, document: BaseChecker, content: SbomContent) -> None:
        """
        Initialize the view.

        Args:
            document: The checker of the document.
            content: What the SBOM holds.
        """
        self._document = document
        self._content = content
        self.components_evaluated = bool(content.component_ids)

    def components_without(self, element_id: str) -> list[tuple[str, str]]:
        """Retrieve the components of the SBOM that miss an element."""
        return [
            (name, spdx_id)
            for name, spdx_id in self._document.components_without(element_id)
            if spdx_id in self._content.component_ids
        ]

    def document_has(self, element_id: str) -> bool:
        """Check if the SBOM has an element, or the document if it is not its own."""
        if element_id == "dependency_relationship":
            return self._content.has_dependency_relationship
        if element_id == "sbom_type":
            return self._content.has_sbom_type
        return self._document.document_has(element_id)


def combine_results(
    document: Mapping[str, RuleResult], sboms: Mapping[str, Mapping[str, RuleResult]]
) -> dict[str, RuleResult]:
    """
    Combine the rule results of a document with those of each of its SBOMs.

    A rule is ``missing`` if it is for the document as a whole or for any SBOM.
    Each finding is listed once. One that is about an SBOM, not a component, has
    the SPDX ID of the SBOM, unless the document as a whole and all its SBOMs
    have it.

    Args:
        document: Rule id to the result of the document as a whole.
        sboms: SPDX ID of each SBOM to its rule results.

    Returns:
        dict[str, RuleResult]: Rule id to the combined result, in the order of
            ``document``.
    """
    combined = {}
    for rule_id, result in document.items():
        findings = dict.fromkeys(result.findings)
        concerned: dict[Finding, dict[str, None]] = {}
        for sbom_id, results in sboms.items():
            for finding in results[rule_id].findings:
                if finding.is_document_level:
                    concerned.setdefault(finding, {})[sbom_id] = None
                else:
                    findings[finding] = None
        for finding, sbom_ids in concerned.items():
            if finding not in findings or len(sbom_ids) < len(sboms):
                findings.pop(finding, None)
                findings |= {replace(finding, component_id=i): None for i in sbom_ids}
        missing = any(r[rule_id].outcome == "missing" for r in sboms.values())
        combined[rule_id] = RuleResult(
            rule_id=rule_id,
            outcome="missing" if missing else result.outcome,
            findings=tuple(findings),
        )
    return combined
