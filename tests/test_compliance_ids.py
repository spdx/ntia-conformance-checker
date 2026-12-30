# SPDX-FileCopyrightText: 2026-present SPDX contributors
# SPDX-FileType: SOURCE
# SPDX-License-Identifier: Apache-2.0

"""Tests for compliance standard ids: exact matching and deprecated ids."""

from __future__ import annotations

import json
import logging
import re
import sys
import warnings
from pathlib import Path

import pytest

from ntia_conformance_checker import main, registry
from ntia_conformance_checker.constants import (
    DEPRECATED_COMPLIANCE_STANDARDS,
    SUPPORTED_COMPLIANCE_STANDARDS,
    SUPPORTED_COMPLIANCE_STANDARDS_DESC,
)
from ntia_conformance_checker.fsct_checker import FSCT3Checker
from ntia_conformance_checker.ntia_checker import NTIAChecker
from ntia_conformance_checker.sbom_checker import SbomChecker

SBOM_FILE = str(Path(__file__).parent / "data" / "spdx3" / "no_elements_missing.json")


def test_ids_match_rule_specs() -> None:
    """A compliance id is the id of its rule spec; a deprecated id maps to one."""
    assert set(registry.spec_ids()) <= set(SUPPORTED_COMPLIANCE_STANDARDS_DESC)
    assert SUPPORTED_COMPLIANCE_STANDARDS == set(SUPPORTED_COMPLIANCE_STANDARDS_DESC)
    assert not SUPPORTED_COMPLIANCE_STANDARDS & set(DEPRECATED_COMPLIANCE_STANDARDS)
    assert set(DEPRECATED_COMPLIANCE_STANDARDS.values()) <= set(
        SUPPORTED_COMPLIANCE_STANDARDS_DESC
    )


@pytest.mark.parametrize("checker_class", [SbomChecker, FSCT3Checker])
def test_deprecated_id(checker_class: type) -> None:
    """A deprecated id warns and gives the checker of the id replacing it."""
    with pytest.warns(DeprecationWarning, match="'fsct3-min' is deprecated"):
        checker = checker_class(SBOM_FILE, compliance="fsct3-min", sbom_spec="spdx3")
    assert isinstance(checker, FSCT3Checker)
    assert checker.compliance_standard == "fsct3"


def test_current_id_does_not_warn() -> None:
    """The current id gives no warning."""
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        checker = SbomChecker(SBOM_FILE, compliance="fsct3", sbom_spec="spdx3")
    assert isinstance(checker, FSCT3Checker)


@pytest.mark.parametrize("compliance", ["fsct3x", "fsct3-max", "ntia2", ""])
def test_unknown_id(compliance: str) -> None:
    """Ids match exactly, not by prefix."""
    with pytest.raises(ValueError, match="Unknown compliance standard"):
        SbomChecker(SBOM_FILE, compliance=compliance, sbom_spec="spdx3")


@pytest.mark.parametrize("option", ["-c", "--conform"])
def test_cli_deprecated_id(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
    option: str,
) -> None:
    """The CLI logs one warning and reports the id replacing it."""
    monkeypatch.setattr(
        sys, "argv", ["sbomcheck", SBOM_FILE, option, "fsct3-min", "-r", "json"]
    )
    with warnings.catch_warnings():
        warnings.simplefilter("error")  # the log line replaces the warning
        with pytest.raises(SystemExit):
            main.main()
    assert "'fsct3-min' is deprecated; use 'fsct3'" in caplog.text
    assert json.loads(capsys.readouterr().out)["complianceStandard"] == "fsct3"


@pytest.mark.parametrize("option", ["--comply", "--conform"])
def test_cli_unknown_id(monkeypatch: pytest.MonkeyPatch, option: str) -> None:
    """An unknown id is a usage error for both option spellings."""
    monkeypatch.setattr(sys, "argv", ["sbomcheck", SBOM_FILE, option, "fsct3x"])
    with pytest.raises(SystemExit) as exc:
        main.main()
    assert exc.value.code == 2


@pytest.mark.parametrize(
    ("compliance", "maturity", "level"),
    [
        ("fsct3", 1, 1),
        ("fsct3", "aspirational", 2),
        ("fsct3-min", "minimum", 0),
        ("ntia", "0", 0),
        ("bsi", 0, 0),
    ],
)
def test_maturity_level(compliance: str, maturity: int | str, level: int) -> None:
    """The factory passes the maturity level, by ordinal or id, to the checker."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        checker = SbomChecker(
            SBOM_FILE, compliance=compliance, sbom_spec="spdx3", maturity=maturity
        )
    assert checker.maturity == level


BAD_LEVELS = [
    (
        "fsct3",
        "3",
        "Unknown maturity level '3' for compliance standard 'fsct3'; "
        "choose from 0 (minimum), 1 (recommended), 2 (aspirational)",
    ),
    ("fsct3", "-1", "Unknown maturity level '-1'"),
    ("fsct3", "deep", "Unknown maturity level 'deep'"),
    (
        "fsct3-min",
        "recommended",
        "Compliance standard 'fsct3-min' is 'fsct3' at maturity level 0; "
        "use 'fsct3' to check level 1",
    ),
    ("ntia", "1", "Compliance standard 'ntia' has only maturity level 0"),
    (
        "bsi",
        "1",
        "Compliance standard 'bsi' has only maturity level 0",
    ),
]


@pytest.mark.parametrize(("compliance", "maturity", "message"), BAD_LEVELS)
def test_bad_maturity_level(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    compliance: str,
    maturity: str,
    message: str,
) -> None:
    """A level that the standard lacks is an error before the file is read:
    the missing file is not reported."""
    monkeypatch.setattr(
        sys, "argv", ["sbomcheck", "missing.json", "-c", compliance, "-m", maturity]
    )
    with pytest.raises(SystemExit) as exc:
        main.main()
    assert exc.value.code == 2
    errors = [r.getMessage() for r in caplog.records if r.levelno == logging.ERROR]
    assert len(errors) == 1
    assert errors[0].startswith(message)

    classes: dict[str, type] = {"ntia": NTIAChecker, "bsi": SbomChecker}
    for checker_class in (SbomChecker, classes.get(compliance, FSCT3Checker)):
        with (
            warnings.catch_warnings(),
            pytest.raises(ValueError, match=re.escape(message)),
        ):
            warnings.simplefilter("ignore", DeprecationWarning)
            checker_class("missing.json", compliance=compliance, maturity=maturity)


@pytest.mark.parametrize(
    ("args", "level"),
    [
        ([], None),
        (["-m", "0"], None),
        (["-m", "recommended"], 1),
        (["--mature", "2"], 2),
    ],
)
def test_cli_maturity_level(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    args: list[str],
    level: int | None,
) -> None:
    """The JSON report has the level only when it is not the default."""
    monkeypatch.setattr(
        sys, "argv", ["sbomcheck", SBOM_FILE, "-c", "fsct3", "-r", "json", *args]
    )
    with pytest.raises(SystemExit) as exc:
        main.main()
    assert exc.value.code == 0
    assert json.loads(capsys.readouterr().out).get("maturityLevel") == level
