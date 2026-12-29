# SPDX-FileCopyrightText: 2026-present SPDX contributors
# SPDX-FileType: SOURCE
# SPDX-License-Identifier: Apache-2.0

"""Tests for the checker that evaluates the rules of a spec."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, Any, get_args

import pytest

from ntia_conformance_checker import (
    FSCT3Checker,
    NTIAChecker,
    RuleBasedChecker,
    SbomChecker,
)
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

NOT_REQUIRED = " (recommended, not required)"
DATA = Path(__file__).parent / "data"
SPDX2 = "no_elements_missing/SPDXJSONExample-v2.3.spdx.json"
SPDX3 = "spdx3/no_elements_missing.json"
NO_SUPPLIER = "spdx3/missing_supplier_name.json"
NO_SUPPLIER2 = "missing_supplier_name/SPDXJSONExample-v2.3.spdx.json"


def _rule(
    element_id: str,
    provision: Provision = "requirement",
    *,
    maturity: int = 0,
    number: int = 1,
) -> SpecRule:
    """A presence rule with the element id as its label."""
    scope = "component" if element_id in COMPONENT_ELEMENT_IDS else "document"
    return SpecRule(
        number=number,
        slug="demo-missing",
        spec_category="c",
        element_id=element_id,
        competency_question=element_id,
        provision=provision,
        maturity=maturity,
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
    assert list(findings) == ["CUSTOM-DEMO-C-001"]
    if element_id == "supplier":
        missing = checker.components_without_suppliers
        assert findings["CUSTOM-DEMO-C-001"] == [
            Finding(component_id=spdx_id, component_name=name)
            for name, spdx_id in missing
        ]
        listed = [("supplier", missing)] if not passes else []
        assert checker.all_components_without_info == (
            listed if provision == "requirement" else []
        )
        assert checker.components_without_advisory_info == (
            listed if provision == "recommendation" else []
        )
    else:
        assert findings["CUSTOM-DEMO-C-001"] == (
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


# Id of a supported standard, as the text and HTML reports need one.
LEVELS = replace(
    _spec(
        _rule("name"),
        _rule("supplier", maturity=1, number=2),
        _rule("sbom_type", "recommendation", maturity=1, number=3),
    ),
    id="fsct3",
)


@pytest.mark.parametrize(
    ("maturity", "level", "rows", "missing", "compliant"),
    [
        (0, 0, ["name"], [], True),
        ("base", 0, ["name"], [], True),
        (1, 1, ["name", "supplier", "sbom_type"], ["supplier"], False),
        ("1", 1, ["name", "supplier", "sbom_type"], ["supplier"], False),
        ("deep", 1, ["name", "supplier", "sbom_type"], ["supplier"], False),
    ],
)
def test_maturity_level(  # pylint: disable=too-many-arguments,too-many-positional-arguments
    capsys: pytest.CaptureFixture[str],
    maturity: int | str,
    level: int,
    rows: list[str],
    missing: list[str],
    compliant: bool,
) -> None:
    """Rules up to the level count; reports state a level above the baseline."""
    checker = RuleBasedChecker(
        str(DATA / NO_SUPPLIER),
        compliance=LEVELS,
        sbom_spec="spdx3",
        maturity=maturity,
    )
    assert checker.maturity == level
    assert [label for label, _ in checker.table_elements] == rows
    assert len(checker.rule_findings()) == len(rows)
    assert [name for name, _ in checker.all_components_without_info] == missing
    assert checker.compliant is compliant

    checker.print_table_output()
    text, html, result = (
        capsys.readouterr().out,
        checker.output_html(),
        checker.output_json(),
    )
    assert ("Maturity level: 1 (deep)\n" in text) is (level == 1)
    assert ("Maturity level: 1 (deep)</p>" in html) is (level == 1)
    assert ("Maturity level" in text + html) is (level == 1)
    assert result.get("maturityLevel") == (level or None)
    assert result["isConformant"] is compliant


@pytest.mark.parametrize(
    ("provisions", "required", "advisory"),
    [
        (("requirement", "recommendation"), True, False),
        (("requirement", "permission"), True, False),
        (("recommendation", "permission"), False, True),
        (("permission",), False, False),
    ],
)
def test_strongest_provision_decides_the_list(
    provisions: tuple[Provision, ...], required: bool, advisory: bool
) -> None:
    """Information is listed once, under the strongest provision about it."""
    rules = [_rule("supplier", p, number=n) for n, p in enumerate(provisions, 1)]
    checker = _check(NO_SUPPLIER, _spec(*rules))
    assert bool(checker.all_components_without_info) is required
    assert bool(checker.components_without_advisory_info) is advisory


def test_only_a_recommendation_is_marked() -> None:
    """A failed requirement or permission is not shown as a recommendation."""
    provisions = get_args(Provision)
    rules = [_rule("supplier", p, number=n) for n, p in enumerate(provisions, 1)]
    checker = _check(NO_SUPPLIER, _spec(*rules))
    marked = checker._advisory_rows  # pylint: disable=protected-access
    assert marked == {provisions.index("recommendation")}


def test_advisory_rule_above_baseline_does_not_block() -> None:
    """A recommendation at a higher level is reported but does not block."""
    checker = RuleBasedChecker(
        str(DATA / NO_SUPPLIER),
        compliance=_spec(_rule("supplier", "recommendation", maturity=1)),
        sbom_spec="spdx3",
        maturity=1,
    )
    assert checker.table_elements == [("supplier", False)]
    assert checker.compliant


@pytest.mark.parametrize("maturity", [-1, 2, "2", "Deep", "", True])
def test_unknown_maturity_level(maturity: int | str) -> None:
    """A level that the spec does not declare is an error."""
    with pytest.raises(ValueError, match=r"choose from 0 \(base\), 1 \(deep\)$"):
        RuleBasedChecker("not-read.json", compliance=LEVELS, maturity=maturity)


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
        (_spec(_rule("cryptographic_hash")), "'demo', rule CUSTOM-DEMO-C-001: Cannot"),
        (_spec(_rule("primary_component")), "'demo', rule CUSTOM-DEMO-C-001: Cannot"),
        (_spec(NO_PROBE), "'demo', rule CUSTOM-DEMO-C-001: active rule has no probe"),
        (_spec(UNKNOWN_PROBE), "'demo', rule CUSTOM-DEMO-C-001: Probe 'nope' not"),
        (
            _spec(BAD_PARAMS),
            "'demo', rule CUSTOM-DEMO-C-001: probe 'require_document_attribute' "
            r"does not take the parameters \['nope'\]",
        ),
        (_spec(NO_CATEGORY), "'demo': Spec 'demo' has no category 'x'"),
        (
            _spec(_rule("supplier"), _rule("name")),
            "'demo': duplicate rule ids: CUSTOM-DEMO-C-001",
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
        (ValueError(), ValueError, "'demo', rule CUSTOM-DEMO-C-001: $"),
        (ValueError("bad"), ValueError, "'demo', rule CUSTOM-DEMO-C-001: bad$"),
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


MISSING = "missing"
# (outcome, notes of the findings)
PRESENT: tuple[str, list[str]] = ("present", [])
NOT_APPLICABLE: tuple[str, list[str]] = ("not-applicable", [])
OUT_OF_SCOPE: tuple[str, list[str]] = ("out-of-scope", [])
NOT_CHECKED: tuple[str, list[str]] = ("not-checked", [])
UNPARSED = (MISSING, ["The SBOM could not be parsed."])
NOT_EVALUATED = (
    MISSING,
    ["No component is reachable from the SBOM root, so none was evaluated."],
)


@pytest.mark.parametrize(
    ("path", "edit", "sbom_specs", "supplier", "author", "compliant"),
    [
        (SPDX3, None, (), PRESENT, PRESENT, True),
        (SPDX3, None, ("spdx3",), PRESENT, PRESENT, True),
        (NO_SUPPLIER, None, (), (MISSING, [""]), PRESENT, False),
        (SPDX3, _empty_root, (), NOT_EVALUATED, PRESENT, False),
        (NO_SUPPLIER2, None, ("spdx3",), NOT_APPLICABLE, NOT_APPLICABLE, False),
        (SPDX2, dict.clear, ("spdx3",), UNPARSED, UNPARSED, False),
        (SPDX3, dict.clear, (), UNPARSED, UNPARSED, False),
    ],
)
def test_rule_outcomes(  # pylint: disable=too-many-arguments,too-many-positional-arguments
    tmp_path: Path,
    path: str,
    edit: Callable[[dict[str, Any]], None] | None,
    sbom_specs: tuple[str, ...],
    supplier: tuple[str, list[str]],
    author: tuple[str, list[str]],
    compliant: bool,
) -> None:
    """Every rule has an outcome, in spec order, and the JSON report lists it."""
    sbom = json.loads((DATA / path).read_text(encoding="utf-8"))
    if edit:
        edit(sbom)
    file = tmp_path / "sbom.json"
    file.write_text(json.dumps(sbom), encoding="utf-8")
    rules = (
        replace(_rule("name"), number=5, maturity=1),
        replace(_rule("supplier"), number=4),
        SpecRule(
            number=3,
            slug="demo-c",
            spec_category="c",
            status="catalogue-only",
            maturity=1,
        ),
        replace(_rule("author"), number=2),
        SpecRule(number=1, slug="demo-a", spec_category="c", status="tbd"),
    )
    spec = replace(_spec(*rules), sbom_specs=sbom_specs)
    checker = RuleBasedChecker(str(file), False, spec, _sbom_spec(path))

    results = checker.rule_results()
    assert [
        (rule_id[-1], r.outcome, [f.note for f in r.findings])
        for rule_id, r in results.items()
    ] == [
        ("5", *OUT_OF_SCOPE),
        ("4", *supplier),
        ("3", *NOT_CHECKED),
        ("2", *author),
        ("1", *NOT_CHECKED),
    ]
    assert checker.compliant is compliant
    uncovered = bool(sbom_specs) and _sbom_spec(path) not in sbom_specs
    messages = [m.validation_message for m in checker.conformance_messages]
    assert any("can only be checked on spdx3 SBOMs" in m for m in messages) is uncovered
    if uncovered:
        assert not checker.all_components_without_info
    assert checker.table_elements == [
        (element_id, outcome == "present")
        for element_id, (outcome, _) in (("supplier", supplier), ("author", author))
        if outcome != "not-applicable"
    ]
    assert checker.rule_findings() == {
        rule_id: list(r.findings)
        for rule_id, r in results.items()
        if r.outcome in ("present", "missing")
    }
    assert checker.output_json()["ruleResults"] == [
        {
            "id": rule_id,
            "outcome": r.outcome,
            "findings": [
                {"id": f.component_id, "name": f.component_name, "note": f.note}
                for f in r.findings
            ],
        }
        for rule_id, r in results.items()
    ]


@pytest.mark.parametrize(
    ("path", "standard", "compliant", "missing"),
    [
        (SPDX3, "ntia", True, []),
        (SPDX3, "fsct3", True, []),
        (NO_SUPPLIER, "ntia", False, ["BOM-NTIA2021-DF-001"]),
        (SPDX2, "ntia", True, []),
    ],
)
def test_standard_outcomes(
    path: str, standard: str, compliant: bool, missing: list[str]
) -> None:
    """The shipped standards' verdicts agree with their rule outcomes."""
    report = _check(path, standard).output_json()
    assert report["isConformant"] is compliant
    assert [
        r["id"] for r in report["ruleResults"] if r["outcome"] == "missing"
    ] == missing


NTIA_ROWS = [
    "All component names provided?",
    "All component versions provided?",
    "All component identifiers provided?",
    "All component suppliers provided?",
    "SBOM author name provided?",
    "SBOM creation timestamp provided?",
    "Dependency relationships provided?",
]
FSCT3_ROWS = [
    *NTIA_ROWS[:4],
    "All component concluded license provided?",
    "All component copyright notice provided?",
    *NTIA_ROWS[4:6],
    "SBOM generation context (SBOM type) provided?",
    NTIA_ROWS[6],
]


@pytest.mark.parametrize(
    ("checker_cls", "rows", "min_elements"),
    [
        (NTIAChecker, NTIA_ROWS, ["name", "version", "identifier", "supplier"]),
        (
            FSCT3Checker,
            FSCT3_ROWS,
            [
                "name",
                "version",
                "identifier",
                "supplier",
                "concluded_license",
                "copyright_text",
            ],
        ),
    ],
)
def test_standard_checkers_report_order(
    checker_cls: type[NTIAChecker] | type[FSCT3Checker],
    rows: list[str],
    min_elements: list[str],
) -> None:
    """NTIA and FSCT3 report their rules in their own order, not spec order."""
    path = "spdx3/no_elements_missing.json"
    checker = checker_cls(str(DATA / path), sbom_spec="spdx3")

    assert isinstance(checker, RuleBasedChecker)
    assert [label for label, _ in checker.table_elements] == rows
    assert checker.MIN_ELEMENTS == checker_cls.MIN_ELEMENTS == min_elements
    in_spec_order = _check(path, checker.spec.id)
    # The class list names the component elements of the rule file.
    assert sorted(in_spec_order.MIN_ELEMENTS) == sorted(min_elements)
    assert sorted(in_spec_order.table_elements) == sorted(checker.table_elements)
    assert in_spec_order.table_elements != checker.table_elements


def _no_sbom_type(sbom: dict[str, Any]) -> None:
    for obj in sbom["@graph"]:
        obj.pop("software_sbomType", None)


def _no_dependency(sbom: dict[str, Any]) -> None:
    sbom["@graph"] = [
        obj
        for obj in sbom["@graph"]
        if obj.get("relationshipType") not in ("contains", "dependsOn")
    ]


def _blank_identifier(sbom: dict[str, Any]) -> None:
    package = {**sbom["packages"][0], "SPDXID": "", "name": "no-id"}
    package.pop("hasFiles", None)
    sbom["packages"].append(package)


REQUIRED_LIST = "Missing required information in these components:"
ADVISORY_LIST = "Missing recommended information in these components:"


@pytest.mark.parametrize(
    ("path", "edit", "standard", "failed", "listed", "compliant"),
    [
        (SPDX3, _no_sbom_type, "fsct3", {"META-003": NOT_REQUIRED}, "", True),
        (SPDX3, _no_dependency, "fsct3", {"COMP-006": ""}, "", False),
        (SPDX3, _no_dependency, "ntia", {"DF-005": ""}, "", False),
        (
            SPDX2,
            _blank_identifier,
            "ntia",
            {"DF-004": NOT_REQUIRED},
            ADVISORY_LIST,
            True,
        ),
        (
            SPDX2,
            _blank_identifier,
            "fsct3",
            {"META-003": NOT_REQUIRED, "COMP-004": ""},
            REQUIRED_LIST,
            False,
        ),
    ],
)
def test_standard_provisions(  # pylint: disable=too-many-arguments,too-many-positional-arguments,too-many-locals
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    path: str,
    edit: Callable[[dict[str, Any]], None],
    standard: str,
    failed: dict[str, str],
    listed: str,
    compliant: bool,
) -> None:
    """A failed recommendation is reported as such, and does not block."""
    sbom = json.loads((DATA / path).read_text(encoding="utf-8"))
    edit(sbom)
    file = tmp_path / "sbom.json"
    file.write_text(json.dumps(sbom), encoding="utf-8")
    checker = SbomChecker(
        str(file), validate=False, compliance=standard, sbom_spec=_sbom_spec(path)
    )
    assert isinstance(checker, RuleBasedChecker)

    findings = {k.split("-", 2)[2]: v for k, v in checker.rule_findings().items()}
    assert {rule for rule, found in findings.items() if found} == set(failed)
    assert checker.compliant is compliant
    assert checker.output_json()["isConformant"] is compliant

    checker.print_table_output()
    text, html = capsys.readouterr().out, checker.output_html()
    checker.print_components_missing_info()
    missing_info = capsys.readouterr().out
    questions = {
        checker.spec.rule_id(rule).split("-", 2)[2]: rule.competency_question
        for rule in checker.spec.rules
    }
    for rule, note in failed.items():
        assert f"{questions[rule]:<46} | False{note}\n" in text
        assert (
            f"{questions[rule]}</td><td class='conformance-res-tab-v'>False{note}</td>"
            in html
        )
    for label in (REQUIRED_LIST, ADVISORY_LIST):
        assert (f"{label}</p>" in html) is (label == listed)
        assert (f"{label}\nidentifier (1): no-id\n" in missing_info) is (
            label == listed
        )


def test_subclass_min_elements_are_kept() -> None:
    """A subclass lists missing information for its own ``MIN_ELEMENTS``."""

    class LicenseChecker(NTIAChecker):
        """NTIA rules, listing components without a concluded license."""

        MIN_ELEMENTS = ["concluded_license"]

    class QuietChecker(NTIAChecker):
        """NTIA rules, listing no component."""

        MIN_ELEMENTS: list[str] = []

    checker = LicenseChecker(str(DATA / SPDX3), sbom_spec="spdx3")
    assert checker.MIN_ELEMENTS == ["concluded_license"]
    quiet = QuietChecker(str(DATA / NO_SUPPLIER), sbom_spec="spdx3")
    assert not quiet.MIN_ELEMENTS and not quiet.all_components_without_info
    assert NTIAChecker(str(DATA / SPDX3), sbom_spec="spdx3").MIN_ELEMENTS == [
        "name",
        "version",
        "identifier",
        "supplier",
    ]


@pytest.mark.parametrize(
    ("checker_cls", "compliance", "message"),
    [
        (NTIAChecker, "fsct3", "Only NTIA Minimum Element compliance"),
        (FSCT3Checker, "ntia", "Only FSCTv3 Minimum Expected compliance"),
    ],
)
def test_standard_checkers_reject_other_ids(
    checker_cls: type[RuleBasedChecker], compliance: str, message: str
) -> None:
    """NTIAChecker and FSCT3Checker are pinned to their own standard."""
    with pytest.raises(ValueError, match=message):
        checker_cls(str(DATA / SPDX3), compliance=compliance, sbom_spec="spdx3")


def test_level_ordinal_wins_over_equal_id() -> None:
    """A level given as a number is an ordinal, even if another level has it as id."""
    levels = (SpecMaturity(level=0, id="1"), SpecMaturity(level=1, id="top"))
    spec = replace(_spec(_rule("supplier")), maturity_levels=levels)
    assert [spec.resolve_maturity(level) for level in (1, "1", "top", 0)] == [
        1,
        1,
        1,
        0,
    ]


@pytest.mark.parametrize(
    ("rule_level", "maturity", "result_of"),
    [(0, 0, None), (1, 1, None), (0, 1, 0), (0, 2, 0), (1, 2, 1)],
)
def test_level_without_rules_is_advised(
    rule_level: int, maturity: int, result_of: int | None
) -> None:
    """A level that adds no rule says which level's result the report gives."""
    spec = _spec(
        _rule("supplier"), replace(_rule("name"), number=2, maturity=rule_level)
    )
    spec = replace(
        spec, maturity_levels=(*spec.maturity_levels, SpecMaturity(level=2, id="top"))
    )
    checker = RuleBasedChecker(
        str(DATA / SPDX3), compliance=spec, sbom_spec="spdx3", maturity=maturity
    )
    messages = [m.validation_message for m in checker.conformance_messages]
    advice = [m for m in messages if "no rule of 'demo' is checked above" in m]
    assert bool(advice) is (result_of is not None)
    if advice:
        assert f"is that of level {result_of}." in advice[0]


def test_missing_info_covers_rules_above_the_baseline() -> None:
    """A subclass's own list is its baseline; deeper rules are added to it."""

    class LicenseChecker(NTIAChecker):
        """Lists components without a concluded license."""

        MIN_ELEMENTS = ["concluded_license"]

    spec = _spec(_rule("supplier"), replace(_rule("name"), number=2, maturity=1))
    checker = RuleBasedChecker(
        str(DATA / SPDX3), compliance=spec, sbom_spec="spdx3", maturity=1
    )
    assert checker.MIN_ELEMENTS == ["supplier", "name"]
    assert LicenseChecker(str(DATA / SPDX3), sbom_spec="spdx3").MIN_ELEMENTS == [
        "concluded_license"
    ]
