# SPDX-FileCopyrightText: 2026 SPDX contributors
# SPDX-FileType: SOURCE
# SPDX-License-Identifier: Apache-2.0

"""Tests for SARIF 2.1.0 output (issue #389)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
import rfc8785

from ntia_conformance_checker.cli_utils import print_output
from ntia_conformance_checker.sbom_checker import SbomChecker

DATA = Path(__file__).parent / "data"
MISSING_SUPPLIER = str(
    DATA / "missing_supplier_name" / "SPDXJSONExample-v2.3.spdx.json"
)
COMPLIANT = str(DATA / "no_elements_missing" / "SPDXJSONExample-v2.3.spdx.json")


def _run(sarif: dict[str, Any]) -> dict[str, Any]:
    """Return the single run of a SARIF log, checking the envelope."""
    assert sarif["version"] == "2.1.0"
    assert sarif["$schema"].endswith("sarif-schema-2.1.0.json")
    assert len(sarif["runs"]) == 1
    run: dict[str, Any] = sarif["runs"][0]
    return run


def test_sarif_ntia_catalogue_and_results() -> None:
    """NTIA rules are catalogued and findings become results."""
    run = _run(SbomChecker(MISSING_SUPPLIER).output_sarif())
    rules = run["tool"]["driver"]["rules"]
    assert [rule["id"] for rule in rules] == [
        f"SBOM-NTIA-DF-{number:03d}" for number in range(1, 8)
    ]
    supplier_rule = rules[0]
    assert supplier_rule["name"] == "NtiaComponentSupplierMissing"
    assert supplier_rule["defaultConfiguration"]["level"] == "error"
    assert supplier_rule["properties"]["elementId"] == "supplier"
    kinds = {
        rel["target"]["toolComponent"]["name"]: rel["kinds"]
        for rel in supplier_rule["relationships"]
    }
    assert kinds == {
        "ntia-minimum-elements": ["superset"],
        "ntia-clauses": ["equal"],
    }
    assert [t["name"] for t in run["taxonomies"]] == [
        "ntia-minimum-elements",
        "ntia-clauses",
    ]
    results = run["results"]
    assert results
    assert {result["ruleId"] for result in results} == {"SBOM-NTIA-DF-001"}
    assert all(result["level"] == "error" for result in results)
    assert all(result["kind"] == "fail" for result in results)
    location = results[0]["locations"][0]
    assert location["physicalLocation"]["artifactLocation"]["uri"].endswith(
        "SPDXJSONExample-v2.3.spdx.json"
    )
    assert location["logicalLocations"][0]["kind"] == "component"
    assert run["properties"]["complianceStandard"] == "ntia"
    assert run["properties"]["isConformant"] is False
    assert run["invocations"] == [{"executionSuccessful": True}]


def test_sarif_compliant_has_no_results() -> None:
    """A conformant SBOM still advertises the catalogue, with no results."""
    run = _run(SbomChecker(COMPLIANT).output_sarif())
    assert len(run["tool"]["driver"]["rules"]) == 7
    assert not run["results"]
    assert run["properties"]["isConformant"] is True


def test_sarif_fsct3_catalogue_only_rules_have_no_results() -> None:
    """Catalogue-only FSCT3 rules appear in the catalogue, never as results."""
    checker = SbomChecker(MISSING_SUPPLIER, compliance="fsct3-min")
    run = _run(checker.output_sarif())
    rule_ids = [rule["id"] for rule in run["tool"]["driver"]["rules"]]
    assert len(rule_ids) == 13
    result_rule_ids = {result["ruleId"] for result in run["results"]}
    assert "SBOM-FSCT3-COMP-003" in result_rule_ids
    assert result_rule_ids.isdisjoint(
        {"SBOM-FSCT3-META-004", "SBOM-FSCT3-COMP-005", "SBOM-FSCT3-COMP-006"}
    )


def test_sarif_parsing_error(tmp_path: Path) -> None:
    """An unparseable SBOM reports a parsing-error result, not a crash."""
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    run = _run(SbomChecker(str(bad)).output_sarif())
    assert run["invocations"] == [{"executionSuccessful": False}]
    assert [result["ruleId"] for result in run["results"]] == ["SBOM-PARSING-ERROR"]


def test_sarif_bsi_without_catalogue() -> None:
    """BSI has no rule catalogue yet; failed requirements are still reported."""
    checker = SbomChecker(
        str(DATA / "bsi" / "missing_bsi_creator.json"),
        compliance="bsi",
        sbom_spec="spdx3",
    )
    run = _run(checker.output_sarif())
    assert run["results"]
    assert {result["ruleId"] for result in run["results"]} <= {
        "SBOM-CONFORMANCE",
        "SBOM-VALIDATION",
    }


@pytest.mark.parametrize("to_file", [True, False])
def test_sarif_output_form(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], to_file: bool
) -> None:
    """A SARIF file is RFC 8785 canonical; stdout is indented, sorted keys."""
    out_file = tmp_path / "report.sarif"
    print_output(
        SbomChecker(MISSING_SUPPLIER),
        output_type="sarif",
        output_file=str(out_file) if to_file else None,
        verbose=False,
    )
    if to_file:
        data = out_file.read_bytes()
        assert data == rfc8785.dumps(json.loads(data))
        assert json.loads(data)["version"] == "2.1.0"
    else:
        out = capsys.readouterr().out
        assert out == json.dumps(json.loads(out), indent=2, sort_keys=True) + "\n"
