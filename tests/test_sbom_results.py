# SPDX-FileCopyrightText: 2026-present SPDX contributors
# SPDX-FileType: SOURCE
# SPDX-License-Identifier: Apache-2.0

"""Tests of the results of each SBOM in a document with several SBOMs."""

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from ntia_conformance_checker import RuleBasedChecker, SbomChecker
from ntia_conformance_checker.base_checker import _DOCUMENT_ELEMENT_ATTRS
from ntia_conformance_checker.model import Finding, RuleResult
from ntia_conformance_checker.registry import get_spec
from ntia_conformance_checker.sbom_view import combine_results

DATA = Path(__file__).parent / "data" / "spdx3"
SBOM1 = "https://spdx.org/spdxdocs/SBOM1-d44af211-2646-43bc-9058-f6aabd30f7ab"
SBOM2 = "https://spdx.org/spdxdocs/SBOM2"
PACKAGE2 = "https://spdx.org/spdxdocs/Package2"


def _load(name: str = "two_sboms.json") -> tuple[Any, dict[str, Any]]:
    """Get an SPDX 3 file, and its elements by SPDX ID, the document as "doc"."""
    data = json.loads((DATA / name).read_text(encoding="utf-8"))
    elements = {e.get("spdxId"): e for e in data["@graph"]}
    doc = next(e for e in data["@graph"] if e["type"] == "SpdxDocument")
    return data, {**elements, "doc": doc}


def _check(tmp_path: Path, data: Any, compliance: str = "ntia") -> Any:
    """Check the content of an SPDX 3 file."""
    path = tmp_path / "sbom.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return SbomChecker(str(path), compliance=compliance, sbom_spec="spdx3")


def _missing_rules(results: dict[str, Any]) -> dict[str, list[str]]:
    """Get the element IDs of the findings, by the end of the rule ID."""
    return {
        rule["id"][-6:]: [finding["id"] for finding in rule["findings"]]
        for rule in results["ruleResults"]
        if rule["outcome"] == "missing"
    }


def _missing(report: dict[str, Any]) -> dict[str, dict[str, list[str]]]:
    """Get the element IDs of the findings of each SBOM, by the end of the rule ID."""
    return {
        sbom["sbomId"]: _missing_rules(sbom["conformantReport"][0])
        for sbom in report["sbomMinReport"]
    }


def _messages(report: dict[str, Any]) -> list[str]:
    """Get the texts of the conformance messages."""
    return [m["message"] for m in report["conformanceMessages"]]


def _add_sbom(data: Any, elements: dict[str, Any], sbom_id: str) -> dict[str, Any]:
    """Add an SBOM with the same content as the first one to the document."""
    sbom = {**elements[SBOM1], "spdxId": sbom_id}
    data["@graph"].append(sbom)
    elements["doc"]["rootElement"].append(sbom_id)
    return sbom


def _verdicts(report: dict[str, Any]) -> list[bool]:
    """Get whether each SBOM conforms."""
    return [s["conformantReport"][0]["isConformant"] for s in report["sbomMinReport"]]


def test_each_sbom_has_its_own_results(tmp_path: Path) -> None:
    """Only the second SBOM lacks a supplier, a version and a dependency."""
    checker = _check(tmp_path, _load()[0])
    report = checker.output_json()
    assert _verdicts(report) == [True, False]
    missing = {"DF-001": [PACKAGE2], "DF-003": [PACKAGE2]}
    assert _missing(report) == {SBOM1: {}, SBOM2: {**missing, "DF-005": ["document"]}}
    # The document has the findings of both, and says which SBOM they are about
    assert report["isConformant"] is False
    assert _missing_rules(report) == {**missing, "DF-005": [SBOM2]}
    results = checker.sbom_results()
    assert [(i, r.compliant) for i, r in results.items()] == [
        (SBOM1, True),
        (SBOM2, False),
    ]
    assert list(results[SBOM2].rule_results) == list(checker.rule_results())


@pytest.mark.parametrize("compliance", ["ntia", "fsct3"])
@pytest.mark.parametrize(
    "name",
    [
        "two_sboms.json",
        "two_sboms_second_without_type.json",
        "two_sboms_sentimentdemo.json",
    ],
)
def test_result_is_that_of_the_only_root(
    tmp_path: Path, name: str, compliance: str
) -> None:
    """The result of an SBOM is that of a document with only this root."""
    data, elements = _load(name)
    sboms = _check(tmp_path, data, compliance).output_json()["sbomMinReport"]
    assert [sbom["sbomId"] for sbom in sboms] == elements["doc"]["rootElement"]
    for sbom in sboms:
        elements["doc"]["rootElement"] = [sbom["sbomId"]]
        alone = _check(tmp_path, data, compliance).output_json()
        assert "sbomMinReport" not in alone
        keys = ("complianceStandard", "isConformant", "ruleResults")
        assert sbom["conformantReport"] == [{key: alone[key] for key in keys}]


def test_source_and_build_sboms_of_a_real_document(tmp_path: Path) -> None:
    """The build SBOM shares some of the source SBOM's packages without supplier."""
    report = _check(tmp_path, _load("two_sboms_sentimentdemo.json")[0]).output_json()
    source, build = (set(m["DF-001"]) for m in _missing(report).values())
    assert (len(source), len(build)) == (13, 4)
    assert build < source


def test_shared_package_counts_for_each_sbom(tmp_path: Path) -> None:
    """A package that both SBOMs reach is in the findings of both."""
    data, elements = _load()
    elements[SBOM1]["rootElement"].append(PACKAGE2)
    missing = _missing(_check(tmp_path, data).output_json())
    assert missing[SBOM1] == {"DF-001": [PACKAGE2], "DF-003": [PACKAGE2]}
    assert missing[SBOM2] == {**missing[SBOM1], "DF-005": ["document"]}


def test_link_to_the_document_does_not_lead_to_other_sboms(tmp_path: Path) -> None:
    """An SBOM does not hold the others if one of its elements refers to the document."""
    data, elements = _load()
    package1 = elements[SBOM1]["rootElement"][0]
    link = {"type": "Relationship", "relationshipType": "contains", "from": package1}
    link |= {"spdxId": "https://example.com/link", "to": [elements["doc"]["spdxId"]]}
    info = elements["doc"]["creationInfo"]
    data["@graph"].append({**link, "creationInfo": info})
    assert _missing(_check(tmp_path, data).output_json())[SBOM1] == {}


def test_sbom_that_is_not_a_root_of_the_document(tmp_path: Path) -> None:
    """It has no result of its own; what it holds counts for the Bom it is in."""
    data, elements = _load()
    bom = "https://example.com/bom"
    data["@graph"].append(
        {
            "type": "Bom",
            "spdxId": bom,
            "creationInfo": elements[SBOM2]["creationInfo"],
            "rootElement": [SBOM2],
        }
    )
    elements["doc"]["rootElement"] = [SBOM1, bom]
    report = _check(tmp_path, data).output_json()
    assert _missing(report) == {
        SBOM1: {},
        bom: {"DF-001": [PACKAGE2], "DF-003": [PACKAGE2], "DF-005": ["document"]},
    }


@pytest.mark.parametrize("by_relationship", [False, True])
def test_package_of_the_document_only(tmp_path: Path, by_relationship: bool) -> None:
    """A package that no SBOM holds counts for the document only."""
    data, elements = _load()
    elements[SBOM2]["rootElement"] = elements[SBOM1]["rootElement"]
    if by_relationship:
        describes = {
            "type": "Relationship",
            "spdxId": "https://example.com/describes",
            "creationInfo": elements[SBOM2]["creationInfo"],
            "relationshipType": "describes",
            "from": elements["doc"]["spdxId"],
            "to": [PACKAGE2],
        }
        data["@graph"].append(describes)
    else:
        elements["doc"]["rootElement"].append(PACKAGE2)
    report = _check(tmp_path, data).output_json()
    assert _missing(report) == {SBOM1: {}, SBOM2: {}}
    assert _missing_rules(report) == {"DF-001": [PACKAGE2], "DF-003": [PACKAGE2]}
    assert report["isConformant"] is False


def test_dependency_relationship_in_one_sbom_only(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The document needs one in each SBOM, wherever it is asked."""
    data, elements = _load()
    package1 = elements[elements[SBOM1]["rootElement"][0]]
    elements[PACKAGE2]["suppliedBy"] = package1["suppliedBy"]
    elements[PACKAGE2]["software_packageVersion"] = "1.0"
    checker = _check(tmp_path, data)
    report = checker.output_json()
    assert _missing_rules(report) == {"DF-005": [SBOM2]}
    assert report["isConformant"] is False
    assert report["dependencyRelationshipsProvided"] is False
    assert checker.check_dependency_relationships() is False
    assert checker.document_has("dependency_relationship") is False
    message = f"An SBOM should declare dependency relationships. SBOM: {SBOM2}"
    assert _messages(report) == [message]
    checker.print_table_output()
    text = capsys.readouterr().out
    assert "Dependency relationships provided?             | False" in text
    assert message in text
    assert message in checker.output_html()


def test_finding_about_the_whole_document_is_listed_once(tmp_path: Path) -> None:
    """Without any dependency relationship, the document has one finding for it."""
    data, _ = _load()
    data["@graph"] = [
        e for e in data["@graph"] if e.get("relationshipType") != "contains"
    ]
    report = _check(tmp_path, data).output_json()
    assert [m["DF-005"] for m in _missing(report).values()] == [["document"]] * 2
    assert _missing_rules(report)["DF-005"] == ["document"]
    assert not _messages(report)


def test_sbom_without_component_hides_no_finding(tmp_path: Path) -> None:
    """The document has the findings of the other SBOM and of the empty one."""
    data, elements = _load()
    contains = next(
        e for e in data["@graph"] if e.get("relationshipType") == "contains"
    )
    elements[SBOM1]["rootElement"] = contains["to"][:1]
    checker = _check(tmp_path, data)
    report = checker.output_json()
    missing = _missing(report)
    assert missing[SBOM1]["DF-001"] == ["document"]  # No component to check
    assert missing[SBOM2]["DF-001"] == [PACKAGE2]
    assert _missing_rules(report)["DF-001"] == [PACKAGE2, SBOM1]
    assert _missing_rules(report)["DF-002"] == [SBOM1]
    assert report["componentNames"] == {
        "nonconformantComponents": [],
        "allProvided": False,
    }
    assert ("All component names provided?", False) in checker.table_elements
    # Once, although four rules are about components
    assert _messages(report) == [
        "No component is reachable from the SBOM root, so none was evaluated. "
        f"SBOM: {SBOM1}"
    ]


def test_component_in_no_sbom_but_in_the_document(tmp_path: Path) -> None:
    """The document has a component, so the finding is about its empty SBOMs."""
    data, elements = _load()
    contains = next(
        e for e in data["@graph"] if e.get("relationshipType") == "contains"
    )
    elements["doc"]["rootElement"].append(PACKAGE2)
    for sbom_id in (SBOM1, SBOM2):
        elements[sbom_id]["rootElement"] = contains["to"][:1]
    report = _check(tmp_path, data).output_json()
    assert _missing_rules(report)["DF-001"] == [PACKAGE2, SBOM1, SBOM2]


@pytest.mark.parametrize("required", [False, True])
@pytest.mark.parametrize("sbom_type", ["Bom", "software_Sbom"])
def test_sbom_without_a_type_next_to_one_with_a_type(
    tmp_path: Path, sbom_type: str, required: bool
) -> None:
    """The document names the SBOM without a type, also if it is a plain Bom."""
    data, elements = _load("two_sboms_second_without_type.json")
    elements[SBOM2] |= {
        "type": sbom_type,
        "rootElement": elements[SBOM1]["rootElement"],
    }
    path = tmp_path / "sbom.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    spec = get_spec("fsct3")
    if required:
        rules = tuple(replace(rule, provision="requirement") for rule in spec.rules)
        spec = replace(spec, rules=rules)
    checker = RuleBasedChecker(str(path), compliance=spec, sbom_spec="spdx3")
    report = checker.output_json()
    assert _missing_rules(report) == {"TA-003": [SBOM2]}
    assert _verdicts(report) == [True, not required]
    assert checker.compliant is not required
    assert [passes for _, passes in checker.table_elements].count(False) == 1
    assert checker.document_has("sbom_type") is False
    (message,) = _messages(report)
    assert message == (
        f"{'' if required else 'Advisory: '}An SBOM should declare its type "
        f"(SBOM generation context). SBOM: {SBOM2}"
    )


def test_three_sboms(tmp_path: Path) -> None:
    """Each SBOM has only its own problem, and the document has them all."""
    data, elements = _load()
    sbom3 = "https://example.com/sbom3"
    package3 = "https://example.com/package3"
    _add_sbom(data, elements, sbom3)["rootElement"] = [package3]
    package = {**elements[PACKAGE2], "spdxId": package3, "name": ""}
    data["@graph"].append({**package, "software_packageVersion": "1"})
    report = _check(tmp_path, data).output_json()
    missing2 = {"DF-001": [PACKAGE2], "DF-003": [PACKAGE2], "DF-005": ["document"]}
    missing3 = {"DF-001": [package3], "DF-002": [package3], "DF-005": ["document"]}
    assert _missing(report) == {SBOM1: {}, SBOM2: missing2, sbom3: missing3}
    assert list(_missing(report)) == [SBOM1, SBOM2, sbom3]  # As in rootElement
    combined = {rule: set(ids) for rule, ids in _missing_rules(report).items()}
    assert combined == {
        "DF-001": {PACKAGE2, package3},
        "DF-002": {package3},
        "DF-003": {PACKAGE2},
        "DF-005": {SBOM2, sbom3},
    }
    assert report["componentIdentifiers"]["allProvided"] is True


def test_message_lists_a_few_sboms_only(tmp_path: Path) -> None:
    """A message stays short if many SBOMs have the same problem."""
    data, elements = _load()
    ids = [f"https://example.com/sbom{i}" for i in range(6)]
    for sbom_id in ids:
        _add_sbom(data, elements, sbom_id)["rootElement"] = [PACKAGE2]
    (message,) = _messages(_check(tmp_path, data).output_json())
    assert message.endswith(f"SBOM: {', '.join([SBOM2, *ids[:4]])} and 2 more")


def test_problem_of_the_document_counts_for_each_sbom(tmp_path: Path) -> None:
    """A document without author, or with an undefined element, has no good SBOM."""
    data, elements = _load()
    elements[SBOM2]["rootElement"] = elements[SBOM1]["rootElement"]
    assert _verdicts(_check(tmp_path, data).output_json()) == [True, True]
    elements["doc"]["rootElement"].append("https://example.com/undefined")
    report = _check(tmp_path, data).output_json()
    assert _verdicts(report) == [False, False]
    assert _missing(report) == {SBOM1: {}, SBOM2: {}}
    elements["doc"]["rootElement"].pop()
    info = {"type": "CreationInfo", "@id": "_:info", "createdBy": []}
    data["@graph"].append({**info, "created": "2026-01-01T00:00:00Z"})
    elements["doc"]["creationInfo"] = "_:info"
    report = _check(tmp_path, data).output_json()
    assert _verdicts(report) == [False, False]
    assert _missing(report) == dict.fromkeys([SBOM1, SBOM2], {"DF-006": ["document"]})
    assert _missing_rules(report) == {"DF-006": ["document"]}


def test_combined_rule_is_missing_without_findings() -> None:
    """The worst outcome wins, whatever the findings."""
    results = [
        {"R": RuleResult(rule_id="R", outcome=outcome)}
        for outcome in ("present", "missing")
    ]
    for document, sbom in (results, results[::-1]):
        assert combine_results(document, {SBOM1: sbom})["R"].outcome == "missing"


def test_combined_findings_are_united() -> None:
    """A finding about a component is kept as it is, and listed once."""
    one, two = (Finding(component_id=i) for i in ("package1", "package2"))
    results = [
        {"R": RuleResult(rule_id="R", outcome="missing", findings=findings)}
        for findings in ((one,), (one, two))
    ]
    combined = combine_results(results[0], {SBOM2: results[1]})
    assert combined["R"].findings == (one, two)


def test_document_elements_that_all_sboms_share() -> None:
    """
    A new document element needs a decision in SbomView.document_has().

    It is read from the document for all SBOMs unless the view has its own.
    """
    own = {"dependency_relationship", "sbom_type"}
    assert _DOCUMENT_ELEMENT_ATTRS.keys() - own == {
        "author",
        "timestamp",
        "spec_version",
    }


@pytest.mark.parametrize(
    ("name", "compliance"),
    [
        ("has_sbom.json", "ntia"),
        ("has_no_sbom.json", "ntia"),
        ("two_sboms.json", "bsi"),
    ],
)
def test_no_results_by_sbom(tmp_path: Path, name: str, compliance: str) -> None:
    """Fewer than two SBOMs, or a checker without rules: no results by SBOM."""
    checker = _check(tmp_path, _load(name)[0], compliance)
    assert "sbomMinReport" not in checker.output_json()
    assert compliance == "bsi" or not checker.sbom_results()
