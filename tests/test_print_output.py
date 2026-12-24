# SPDX-FileCopyrightText: 2026 SPDX contributors
# SPDX-FileType: SOURCE
# SPDX-License-Identifier: Apache-2.0

"""Tests that the text report honors --output-file like json and html."""

from pathlib import Path

import pytest

from ntia_conformance_checker.cli_utils import print_output
from ntia_conformance_checker.sbom_checker import SbomChecker

SBOM_FILE = str(Path(__file__).parent / "data" / "spdx3" / "no_elements_missing.json")


def test_print_output_to_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """With an output file, the text report goes to the file, not stdout."""
    out = tmp_path / "report.txt"
    checker = SbomChecker(SBOM_FILE, sbom_spec="spdx3")
    assert print_output(
        checker, output_type="print", output_file=str(out), verbose=True
    )
    assert capsys.readouterr().out == ""
    text = out.read_text(encoding="utf-8")
    assert "Conformance Results" in text
    assert "Conformant: True" in text


def test_print_output_to_console(capsys: pytest.CaptureFixture[str]) -> None:
    """Without an output file, the text report still prints to stdout."""
    checker = SbomChecker(SBOM_FILE, sbom_spec="spdx3")
    assert print_output(checker, output_type="print", output_file=None, verbose=False)
    assert "Conformance Results" in capsys.readouterr().out


def test_print_output_write_failure(tmp_path: Path) -> None:
    """A text report file that cannot be written gives False."""
    checker = SbomChecker(SBOM_FILE, sbom_spec="spdx3")
    assert not print_output(
        checker, output_type="print", output_file=str(tmp_path), verbose=False
    )
