# SPDX-FileCopyrightText: 2026-present SPDX contributors
# SPDX-FileType: SOURCE
# SPDX-License-Identifier: Apache-2.0

"""Tests for the checker that evaluates the rules of a spec."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest

from ntia_conformance_checker import FSCT3Checker, NTIAChecker, RuleBasedChecker
from ntia_conformance_checker.model import COMPONENT_ELEMENT_IDS, Finding
from ntia_conformance_checker.probes._registry import _PROBES
from ntia_conformance_checker.spec import (
    ProbeRef,
    Provision,
    Spec,
    SpecCategory,
    SpecMaturity,
    SpecRule,
)

if TYPE_CHECKING:
    from collections.abc import Callable

DATA = Path(__file__).parent / "data"
SPDX2 = "no_elements_missing/SPDXJSONExample-v2.3.spdx.json"
SPDX3 = "spdx3/no_elements_missing.json"
NO_SUPPLIER = "spdx3/missing_supplier_name.json"


def _rule(element_id: str, provision: Provision = "requirement") -> SpecRule:
    """A presence rule with the element id as its label."""
    scope = "component" if element_id in COMPONENT_ELEMENT_IDS else "document"
    return SpecRule(
        number=1,
        slug="demo-missing",
        spec_category="c",
        element_id=element_id,
        competency_question=element_id,
        provision=provision,
        probe=ProbeRef(
            name=f"require_{scope}_attribute", params={"attribute": element_id}
        ),
    )


def _spec(*rules: SpecRule) -> Spec:
    """A spec with a baseline and a deeper maturity level."""
    return Spec(
        id="demo",
        title="Demo",
        categories=(SpecCategory(id="c", code="C", title="C"),),
        maturity_levels=(
            SpecMaturity(level=0, id="base"),
            SpecMaturity(level=1, id="deep"),
        ),
        rules=rules,
    )


def _sbom_spec(path: str) -> str:
    """SBOM specification of a test file, from its path."""
    return "spdx3" if "spdx3" in path else "spdx2"


def _check(path: str, compliance: str | Spec) -> RuleBasedChecker:
    """Check a file under ``tests/data``."""
    return RuleBasedChecker(
        str(DATA / path), compliance=compliance, sbom_spec=_sbom_spec(path)
    )


@pytest.mark.parametrize(
    ("path", "element_id", "provision", "passes", "compliant"),
    [
        (SPDX3, "supplier", "requirement", True, True),
        (NO_SUPPLIER, "supplier", "requirement", False, False),
        (NO_SUPPLIER, "supplier", "recommendation", False, True),
        (NO_SUPPLIER, "supplier", "permission", False, True),
        (SPDX3, "sbom_type", "requirement", True, True),
        (SPDX2, "sbom_type", "requirement", False, False),
        (SPDX2, "sbom_type", "recommendation", False, True),
    ],
)
def test_rule_result(
    path: str, element_id: str, provision: Provision, passes: bool, compliant: bool
) -> None:
    """A failed rule is reported, and blocks only if it is a requirement."""
    spec = _spec(_rule(element_id, provision))
    checker = _check(path, spec)

    assert checker.spec is spec
    assert checker.compliance_standard == "demo"
    assert checker.table_elements == [(element_id, passes)]
    assert checker.compliant is compliant

    findings = checker.rule_findings()
    assert list(findings) == ["SBOM-DEMO-C-001"]
    if element_id == "supplier":
        missing = checker.components_without_suppliers
        assert findings["SBOM-DEMO-C-001"] == [
            Finding(component_id=spdx_id, component_name=name)
            for name, spdx_id in missing
        ]
        assert checker.all_components_without_info == (
            [] if passes else [("supplier", missing)]
        )
    else:
        assert findings["SBOM-DEMO-C-001"] == (
            [] if passes else [Finding(component_id="document")]
        )


def test_only_active_baseline_rules_are_evaluated() -> None:
    """Rules above the baseline, or not active, are left out everywhere."""
    probe = ProbeRef(
        name="require_component_attribute", params={"attribute": "supplier"}
    )
    checker = _check(
        NO_SUPPLIER,
        _spec(
            SpecRule(
                number=1, slug="demo-a", spec_category="c", maturity=1, probe=probe
            ),
            SpecRule(number=2, slug="demo-b", spec_category="c", status="tbd"),
        ),
    )
    assert not checker.rule_findings()
    assert not checker.table_elements
    assert not checker.all_components_without_info
    assert checker.compliant


NO_PROBE = SpecRule(number=1, slug="demo-a", spec_category="c")
UNKNOWN_PROBE = SpecRule(
    number=1, slug="demo-a", spec_category="c", probe=ProbeRef(name="nope")
)
BAD_PARAMS = SpecRule(
    number=1,
    slug="demo-a",
    spec_category="c",
    probe=ProbeRef(name="require_document_attribute", params={"nope": "author"}),
)
NO_CATEGORY = SpecRule(number=1, slug="demo-a", spec_category="x")


@pytest.mark.parametrize(
    ("compliance", "message"),
    [
        ("", "No compliance standard given"),
        ("unknown", "Unknown compliance standard: 'unknown'"),
        (_spec(_rule("cryptographic_hash")), "'demo', rule SBOM-DEMO-C-001: Cannot"),
        (_spec(_rule("primary_component")), "'demo', rule SBOM-DEMO-C-001: Cannot"),
        (_spec(NO_PROBE), "'demo', rule SBOM-DEMO-C-001: active rule has no probe"),
        (_spec(UNKNOWN_PROBE), "'demo', rule SBOM-DEMO-C-001: Probe 'nope' not"),
        (
            _spec(BAD_PARAMS),
            "'demo', rule SBOM-DEMO-C-001: probe 'require_document_attribute' "
            r"does not take the parameters \['nope'\]",
        ),
        (_spec(NO_CATEGORY), "'demo': Spec 'demo' has no category 'x'"),
        (
            _spec(_rule("supplier"), _rule("name")),
            "'demo': duplicate rule ids: SBOM-DEMO-C-001",
        ),
    ],
)
def test_unusable_spec(compliance: str | Spec, message: str) -> None:
    """A spec that cannot be evaluated is an error at construction."""
    with pytest.raises(ValueError, match=message):
        _check(SPDX3, compliance)


@pytest.mark.parametrize(
    ("error", "raised", "message"),
    [
        (ValueError(), ValueError, "'demo', rule SBOM-DEMO-C-001: $"),
        (ValueError("bad"), ValueError, "'demo', rule SBOM-DEMO-C-001: bad$"),
        (TypeError("bug"), TypeError, "^bug$"),
    ],
)
def test_probe_error(
    monkeypatch: pytest.MonkeyPatch,
    error: Exception,
    raised: type[Exception],
    message: str,
) -> None:
    """Only a ValueError of a probe is an error of the spec."""

    def probe(_checker: object, attribute: str) -> list[Finding]:
        raise error

    monkeypatch.setitem(_PROBES, "require_document_attribute", probe)
    with pytest.raises(raised, match=message):
        _check(SPDX3, _spec(_rule("author")))


def test_element_of_probe_is_listed() -> None:
    """The element that a probe reads is listed, whatever the rule calls it."""
    rule = replace(_rule("supplier"), element_id="")
    assert _check(NO_SUPPLIER, _spec(rule)).MIN_ELEMENTS == ["supplier"]


def test_unparsed_document_is_not_compliant(tmp_path: Path) -> None:
    """A spec without rules does not accept a document that was not parsed."""
    file = tmp_path / "sbom.json"
    file.write_text("{}", encoding="utf-8")
    checker = RuleBasedChecker(str(file), False, _spec(), "spdx3")
    assert not checker.compliant
    assert not checker.check_compliance()


def _invalid_location(sbom: dict[str, Any]) -> None:
    sbom["packages"][0]["downloadLocation"] = "not a location"


def _empty_root(sbom: dict[str, Any]) -> None:
    for obj in sbom["@graph"]:
        if obj["type"] == "software_Sbom":
            obj["rootElement"] = []


def _missing_root(sbom: dict[str, Any]) -> None:
    for obj in sbom["@graph"]:
        if obj["type"] == "software_Sbom":
            obj["rootElement"].append("https://example.com/undefined")


@pytest.mark.parametrize(
    ("path", "edit", "validate", "element_id", "passes", "compliant"),
    [
        (SPDX2, _invalid_location, True, "name", True, False),
        (SPDX2, _invalid_location, False, "name", True, True),
        (SPDX3, _missing_root, False, "name", True, False),
        (SPDX3, _empty_root, False, "name", False, False),
        (SPDX3, _empty_root, False, "author", True, True),
        (SPDX2, dict.clear, True, "name", False, False),
        (SPDX3, dict.clear, True, "author", False, False),
    ],
)
def test_verdict_gates(  # pylint: disable=too-many-arguments,too-many-positional-arguments
    tmp_path: Path,
    path: str,
    edit: Callable[[dict[str, Any]], None],
    validate: bool,
    element_id: str,
    passes: bool,
    compliant: bool,
) -> None:
    """The verdict also needs a parsed, valid and complete document, and
    component rules need a component to evaluate."""
    sbom = json.loads((DATA / path).read_text(encoding="utf-8"))
    edit(sbom)
    file = tmp_path / "sbom.json"
    file.write_text(json.dumps(sbom), encoding="utf-8")
    checker = RuleBasedChecker(
        str(file), validate, _spec(_rule(element_id)), _sbom_spec(path)
    )
    assert checker.table_elements == [(element_id, passes)]
    assert checker.compliant is compliant


PARITY_FILES = [
    SPDX2,
    "no_elements_missing/SPDXTagExample-v2.3.spdx",
    "missing_author_name/SPDXJSONExample-v2.3.spdx.json",
    "missing_component_name/SPDXJsonExample.json",
    "missing_component_version/SPDXJSONExample-v2.3.spdx.json",
    "missing_concluded_license/SPDXJSONExample-v2.3.spdx.json",
    "missing_dependency_relationships/SPDXJSONExample-v2.3.spdx.json",
    "missing_supplier_name/SPDXJSONExample-v2.3.spdx.json",
    "missing_timestamp/SPDXJSONExample-v2.3.spdx.json",
    "missing_unique_identifiers/SPDXJSONExample-v2.3.spdx.json",
    SPDX3,
    NO_SUPPLIER,
    "spdx3/has_no_sbom.json",
    "spdx3/missing_spdxdocument_node.json",
    "spdx3/missing_unique_identifiers.json",
    "spdx3/missing_version.json",
    "spdx3/two_sboms_second_without_type.json",
    "graph_connectivity/disconnected_component/disconnected_component_spdx2.json",
    "graph_connectivity/missing_relationship_target/"
    "missing_relationship_target_spdx2.json",
    "graph_connectivity/missing_relationship_target/"
    "missing_relationship_target_spdx3.json",
]


@pytest.mark.parametrize("path", PARITY_FILES)
@pytest.mark.parametrize(
    ("spec_id", "checker_cls"), [("ntia", NTIAChecker), ("fsct3", FSCT3Checker)]
)
def test_parity(
    path: str, spec_id: str, checker_cls: type[NTIAChecker] | type[FSCT3Checker]
) -> None:
    """The packaged specs give the results of the hand-coded checkers.

    Only the order of the rows and of the missing information may differ: it
    follows the spec.
    """
    expected = checker_cls(str(DATA / path), sbom_spec=_sbom_spec(path))
    checker = _check(path, spec_id)

    assert checker.compliant == expected.compliant
    assert sorted(checker.table_elements) == sorted(expected.table_elements)
    assert sorted(checker.all_components_without_info) == sorted(
        expected.all_components_without_info
    )
