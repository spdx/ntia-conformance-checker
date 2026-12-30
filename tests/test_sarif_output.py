# SPDX-FileCopyrightText: 2026-present SPDX contributors
# SPDX-FileType: SOURCE
# SPDX-License-Identifier: Apache-2.0

"""Tests for the SARIF report.

Clause numbers are those of SARIF 2.1.0 incorporating Errata 01.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from ntia_conformance_checker import (
    BaseChecker,
    SbomChecker,
)

DATA = Path(__file__).parent / "data"
SPDX2 = "no_elements_missing/SPDXJSONExample-v2.3.spdx.json"
SPDX3 = "spdx3/no_elements_missing.json"
NO_SUPPLIER2 = "missing_supplier_name/SPDXJSONExample-v2.3.spdx.json"
NO_SUPPLIER3 = "spdx3/missing_supplier_name.json"


def _check(path: str, compliance: str) -> BaseChecker:
    """Check a file under ``tests/data``."""
    sbom_spec = "spdx3" if "spdx3" in path else "spdx2"
    checker: BaseChecker = SbomChecker(
        str(DATA / path), compliance=compliance, sbom_spec=sbom_spec
    )
    return checker


def _run(checker: BaseChecker) -> dict[str, Any]:
    """Get the only run of a log, after checks that hold for every log."""
    log = checker.output_sarif()
    assert list(log) == ["version", "$schema", "runs"]
    assert log["version"] == "2.1.0"
    run: dict[str, Any] = json.loads(json.dumps(log))["runs"][0]
    assert run["properties"]["conformant"] is checker.compliant
    return run


@pytest.mark.parametrize("standard", ["ntia", "fsct3"])
@pytest.mark.parametrize("path", [SPDX2, SPDX3, NO_SUPPLIER2, NO_SUPPLIER3])
def test_verdict(standard: str, path: str) -> None:
    """The run has the verdict and what it is about."""
    checker = _check(path, standard)
    assert _run(checker)["properties"] == {
        "conformant": checker.compliant,
        "complianceStandard": standard,
        "sbomSpec": checker.sbom_spec,
        "sbomName": checker.sbom_name,
        "componentsEvaluated": checker.components_evaluated,
    }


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


@pytest.mark.parametrize("file", ["", "no\0file.json"])
def test_no_file(file: str) -> None:
    """Without a file that can be read, the log says so."""
    checker = SbomChecker(file, compliance="ntia")
    checker.parsing_errors.clear()
    run = _run(checker)
    assert "could not be read" in str(run["invocations"][0])


def test_message_is_literal() -> None:
    """Text from the SBOM makes no placeholder (§3.11.5)."""
    checker = _check(SPDX2, "ntia")
    checker.doc = None
    checker.parsing_errors.extend(["No {0}."] * 2)
    (error,) = _run(checker)["invocations"][0]["toolExecutionNotifications"]
    assert error["message"]["text"] == "No {{0}}."
