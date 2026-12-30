# SPDX-FileCopyrightText: 2026-present SPDX contributors
# SPDX-FileType: SOURCE
# SPDX-License-Identifier: Apache-2.0

"""Tests for the SARIF report.

Clause numbers are those of SARIF 2.1.0 incorporating Errata 01.
"""

from __future__ import annotations

import json
import re
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from ntia_conformance_checker import (
    BaseChecker,
    RuleBasedChecker,
    SbomChecker,
)
from ntia_conformance_checker.registry import get_spec
from ntia_conformance_checker.spec import SpecMaturity, SpecTaxonomies

DATA = Path(__file__).parent / "data"
SPDX2 = "no_elements_missing/SPDXJSONExample-v2.3.spdx.json"
SPDX3 = "spdx3/no_elements_missing.json"
NO_SUPPLIER2 = "missing_supplier_name/SPDXJSONExample-v2.3.spdx.json"
NO_SUPPLIER3 = "spdx3/missing_supplier_name.json"
SUPPLIER_RULE = "BOM-NTIA2021-DF-001"

UNCHECKED = ("not-applicable", "out-of-scope", "not-checked")


def _check(path: str, compliance: str) -> BaseChecker:
    """Check a file under ``tests/data``."""
    sbom_spec = "spdx3" if "spdx3" in path else "spdx2"
    checker: BaseChecker = SbomChecker(
        str(DATA / path), compliance=compliance, sbom_spec=sbom_spec
    )
    return checker


def _check_rules(path: str, compliance: str) -> RuleBasedChecker:
    """Check a file under ``tests/data`` with a rule-based checker."""
    checker = _check(path, compliance)
    assert isinstance(checker, RuleBasedChecker)
    return checker


def _run(checker: BaseChecker) -> dict[str, Any]:
    """Get the only run of a log, after checks that hold for every log."""
    log = checker.output_sarif()
    assert list(log) == ["version", "$schema", "runs"]
    assert log["version"] == "2.1.0"
    run: dict[str, Any] = json.loads(json.dumps(log))["runs"][0]
    rules = run["tool"]["driver"]["rules"]
    for result in run["results"]:
        assert rules[result["ruleIndex"]]["id"] == result["ruleId"]
        # Tools that do not read "kind" show every result as a problem.
        assert result["kind"] == "fail"
        assert result["level"] in ("error", "warning", "note")
    assert run["properties"]["conformant"] is checker.compliant
    return run


@pytest.mark.parametrize("standard", ["ntia", "fsct3"])
@pytest.mark.parametrize("path", [SPDX2, SPDX3, NO_SUPPLIER2, NO_SUPPLIER3])
def test_rules_and_results(standard: str, path: str) -> None:
    """Rules are those of the spec; results agree with ``rule_results()``."""
    checker = _check_rules(path, standard)
    run = _run(checker)
    outcomes = checker.rule_results()
    spec = checker.spec
    rules = {rule["id"]: rule for rule in run["tool"]["driver"]["rules"]}

    assert run["properties"]["complianceStandard"] == standard
    assert run["properties"]["maturityTarget"] == 0
    assert run["properties"]["sbomName"] == checker.sbom_name
    assert run["properties"]["componentsEvaluated"] == checker.components_evaluated
    assert run["properties"]["ruleOutcomes"] == {
        rule_id: result.outcome for rule_id, result in outcomes.items()
    }
    (taxonomy,) = run["taxonomies"]
    assert run["tool"]["driver"]["supportedTaxonomies"] == [
        {"name": taxonomy["name"], "guid": taxonomy["guid"]}
    ]
    taxa = {taxon["id"]: taxon["guid"] for taxon in taxonomy["taxa"]}
    assert len(set(taxa.values())) == len(taxa)
    for rule in spec.emitted_rules():
        rule_id = spec.rule_id(rule)
        assert rules[rule_id]["defaultConfiguration"] == {
            "enabled": outcomes[rule_id].outcome not in UNCHECKED,
            "level": spec.severity(rule),
        }
        assert rules[rule_id]["helpUri"] == spec.rule_uri(rule)
        assert rules[rule_id]["name"] == spec.report_name(rule)
        assert rules[rule_id]["properties"]["elementId"] == rule.element_id
        full = rules[rule_id]["fullDescription"]["text"]
        assert f" This is a {rule.provision} of " in full
        (relationship,) = rules[rule_id]["relationships"]
        assert relationship["kinds"] == ["superset"]
        # §3.52.2: a reference needs a GUID or an index.
        assert relationship["target"] == {
            "id": rule.spec_category,
            "guid": taxa[rule.spec_category],
            "toolComponent": {"name": taxonomy["name"], "guid": taxonomy["guid"]},
        }
        assert ("did not check it" in full) == (outcomes[rule_id].outcome in UNCHECKED)
        assert ("does not cover" in full) == (
            rule.element_id == "dependency_relationship"
        )

        kinds = [r["kind"] for r in run["results"] if r["ruleId"] == rule_id]
        expected: dict[str, list[str]] = {
            "present": [],
            "missing": ["fail"] * len(outcomes[rule_id].findings),
            "out-of-scope": [],
            "not-checked": [],
        }
        assert kinds == expected[outcomes[rule_id].outcome]


@pytest.mark.parametrize(
    ("path", "rule_id", "element", "level"),
    [
        (NO_SUPPLIER2, SUPPLIER_RULE, True, "error"),
        (SPDX2, "BOM-FSCT2024-META-003", False, "warning"),
    ],
)
def test_fail_result(
    path: str,
    rule_id: str,
    element: bool,
    level: str,
) -> None:
    """A finding has the level of its rule and names the component."""
    checker = _check_rules(path, "ntia" if "NTIA" in rule_id else "fsct3")
    finding = checker.rule_results()[rule_id].findings[0]
    result = next(r for r in _run(checker)["results"] if r["ruleId"] == rule_id)
    assert result["level"] == level
    if element:
        (location,) = result["locations"]
        (logical,) = location["logicalLocations"]
        assert logical == {
            "name": finding.component_id,
            "kind": "package",
            "properties": {"elementName": finding.component_name},
        }
        assert finding.component_name in result["message"]["text"]
    else:
        assert not result["locations"]
        assert result["message"]["text"].startswith("The SBOM document is missing ")


@pytest.mark.parametrize(
    ("changes", "levels"),
    [
        ({"provision": "recommendation"}, {"warning"}),
        ({"provision": "permission"}, set()),
        ({"sbom_specs": ("spdx3",)}, set()),
    ],
)
def test_other_outcomes(changes: dict[str, Any], levels: set[str]) -> None:
    """Only a missing requirement or recommendation is a problem."""
    spec = get_spec("ntia")
    rule = spec.rules[0]
    if "provision" in changes:
        rule = replace(rule, **changes)
        changes = {}
    spec = replace(spec, rules=(rule,), **changes)
    run = _run(RuleBasedChecker(str(DATA / NO_SUPPLIER2), compliance=spec))
    results = [r for r in run["results"] if r["ruleId"] == SUPPLIER_RULE]
    assert {r["level"] for r in results} == levels


@pytest.mark.parametrize("maturity", [0, 1])
def test_rule_above_the_baseline(maturity: int) -> None:
    """The run enables a rule that is off by default (§3.20.5, §3.50.1)."""
    spec = get_spec("ntia")
    rule = replace(spec.rules[0], maturity=1, check_limitation="Not all.")
    levels = tuple(SpecMaturity(level=n, id=f"m{n}", title="") for n in (0, 1))
    spec = replace(spec, rules=(spec.rules[1], rule), maturity_levels=levels)
    path = str(DATA / NO_SUPPLIER2)
    checker = RuleBasedChecker(path, False, compliance=spec, maturity=maturity)
    run = _run(checker)
    assert run["properties"]["maturityTarget"] == maturity
    assert run["properties"]["sbomSpec"] == "spdx2"
    rules = run["tool"]["driver"]["rules"]
    index = next(i for i, r in enumerate(rules) if r["id"] == SUPPLIER_RULE)
    assert rules[index]["defaultConfiguration"]["enabled"] is False
    assert ("Not all." in rules[index]["fullDescription"]["text"]) == (maturity == 1)
    overrides = run["invocations"][0].get("ruleConfigurationOverrides", [])
    override = {
        "descriptor": {"id": SUPPLIER_RULE, "index": index},
        "configuration": {"enabled": True},
    }
    assert overrides == [override] * maturity


def test_standard_that_does_not_apply() -> None:
    """Rules that do not apply to the SBOM are not checked (§3.50.2)."""
    spec = replace(get_spec("ntia"), sbom_specs=("spdx3",))
    run = _run(RuleBasedChecker(str(DATA / SPDX2), compliance=spec))
    assert set(run["properties"]["ruleOutcomes"].values()) == {"not-applicable"}
    rules = [r for r in run["tool"]["driver"]["rules"] if r["id"].startswith("BOM-")]
    assert len(rules) == len(spec.rules)
    assert not any(r["defaultConfiguration"]["enabled"] for r in rules)


@pytest.mark.parametrize("uri", ["", "https://example.org/"])
def test_rule_with_little_metadata(uri: str) -> None:
    """A rule is described without a warning text or an address."""
    spec = get_spec("ntia")
    rule = replace(
        spec.rules[0], warning="", spec_clause_uri="", spec_clause_name="A [b]*"
    )
    spec = replace(spec, uri=uri, rules=(rule,))
    run = _run(RuleBasedChecker(str(DATA / SPDX2), compliance=spec))
    described = run["tool"]["driver"]["rules"][-1]
    short = f"{rule.element_description} is missing."
    assert described["shortDescription"]["text"] == short
    assert described["help"]["text"].endswith("A [b]*.")
    assert described.get("helpUri", "") == uri
    if uri:
        link = rf"A \[b\]\*](<{uri}>)."
        assert described["help"]["markdown"].endswith(link)
    else:
        assert "markdown" not in described["help"]


def test_spec_without_taxonomy_and_sbom_without_components(tmp_path: Path) -> None:
    """There is no taxonomy to refer to; the note of a finding is its message."""
    sbom = tmp_path / "sbom.json"
    data = json.loads((DATA / SPDX2).read_text(encoding="utf-8"))
    for key in ("packages", "relationships", "documentDescribes"):
        data.pop(key, None)
    sbom.write_text(json.dumps(data), encoding="utf-8")
    spec = replace(get_spec("ntia"), taxonomies=SpecTaxonomies())
    checker = RuleBasedChecker(str(sbom), compliance=spec)
    (finding,) = checker.rule_results()[SUPPLIER_RULE].findings
    run = _run(checker)
    assert "taxonomies" not in run
    assert "supportedTaxonomies" not in run["tool"]["driver"]
    assert not any(r.get("relationships") for r in run["tool"]["driver"]["rules"])
    texts = [
        r["message"]["text"] for r in run["results"] if r["ruleId"] == SUPPLIER_RULE
    ]
    assert finding.note
    assert texts == [finding.note]


def test_maturity_level_without_rules() -> None:
    """A remark on the chosen level is no problem of the SBOM (§3.20.22)."""
    levels = tuple(SpecMaturity(level=n, id=f"m{n}", title="") for n in (0, 1))
    spec = replace(get_spec("ntia"), maturity_levels=levels)
    checker = RuleBasedChecker(str(DATA / SPDX2), compliance=spec, maturity=1)
    assert len(checker.conformance_messages) == 1
    message = checker.conformance_messages[0]
    run = _run(checker)
    assert not run["results"]
    (remark,) = run["invocations"][0]["toolConfigurationNotifications"]
    assert remark["level"] == "note"
    assert remark["message"]["text"] == message.validation_message
    descriptor = remark["descriptor"]
    notifications = run["tool"]["driver"]["notifications"]
    assert notifications[descriptor["index"]]["id"] == descriptor["id"]


@pytest.mark.parametrize("standard", ["ntia", "fsct3", "bsi"])
@pytest.mark.parametrize("sbom_spec", ["spdx2", "spdx3"])
def test_unparsable_file(tmp_path: Path, standard: str, sbom_spec: str) -> None:
    """The run failed: there is an error notification, and no result."""
    sbom = tmp_path / "sbom.json"
    sbom.write_text("{", encoding="utf-8")
    run = _run(SbomChecker(str(sbom), compliance=standard, sbom_spec=sbom_spec))
    (invocation,) = run["invocations"]
    assert invocation["executionSuccessful"] is False
    levels = {n["level"] for n in invocation["toolExecutionNotifications"]}
    assert levels == {"error"}
    assert not run["results"]
    assert "could not be read" not in str(invocation)
    outcomes = run["properties"].get("ruleOutcomes", {})
    assert ("missing" in outcomes.values()) == (standard != "bsi")


@pytest.mark.parametrize("file", ["", "no\0file.json"])
def test_no_file(file: str) -> None:
    """Without a file that can be read, the log says so."""
    checker = SbomChecker(file, compliance="ntia")
    checker.parsing_errors.clear()
    run = _run(checker)
    assert "could not be read" in str(run["invocations"][0])


def test_taxon_guids_are_stable() -> None:
    """The GUID of a taxon is the same in every run and version."""
    (taxonomy,) = _run(_check(SPDX2, "ntia"))["taxonomies"]
    assert taxonomy["taxa"][0]["guid"] == "ee45ac73-770a-5ef5-b988-f93e56b59a18"


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("[{0}](x:y)", r"\[{{0}}\](x:y)"),
        (r"[click\](http://evil.example)", r"\[click\\\](http://evil.example)"),
        (r"[click\\](x:y)", r"\[click\\\\\](x:y)"),
        ("[[a]](1)", r"\[\[a\]\](1)"),
        (r"C:\a [b] {c}", r"C:\a [b] {{c}}"),
    ],
)
def test_message_is_literal(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, name: str, expected: str
) -> None:
    """
    Text from the SBOM makes no placeholder (§3.11.5) or link (§3.11.6).

    Escaping link syntax is logged as one warning.
    """
    text = (DATA / NO_SUPPLIER2).read_text(encoding="utf-8")
    sbom = tmp_path / "sbom.json"
    sbom.write_text(text.replace('"glibc"', json.dumps(name)), encoding="utf-8")
    results = _run(SbomChecker(str(sbom), compliance="ntia"))["results"]
    texts = [r["message"]["text"] for r in results]
    assert any(f"'{expected}'" in text for text in texts)
    # The syntax of §3.11.6, up to the link destination.
    link = re.compile(r"\[([^\\\[\]]|\\[\\\[\]])*\]\(")
    assert not any(link.search(text) for text in texts)
    assert caplog.text.count("have link syntax") == ("](" in name)
