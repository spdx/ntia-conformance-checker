# SPDX-FileCopyrightText: 2026 SPDX contributors
# SPDX-FileType: SOURCE
# SPDX-License-Identifier: Apache-2.0

"""Tests that reports are sorted and JSON is written in a stable form."""

import json
from pathlib import Path

import pytest
import rfc8785
from spdx_tools.spdx.validation.validation_message import (
    SpdxElementType,
    ValidationContext,
    ValidationMessage,
)

from ntia_conformance_checker.cli_utils import print_output
from ntia_conformance_checker.report import (
    get_validation_messages_html,
    get_validation_messages_json,
    get_validation_messages_text,
)
from ntia_conformance_checker.sbom_checker import SbomChecker

SBOM_FILE = str(
    Path(__file__).parent
    / "data/graph_connectivity/unordered_output/unordered_output_spdx3.json"
)
P = "https://example.com/unordered/"


def test_graph_validation_sorted() -> None:
    """Lists from sets or unordered relationships come out sorted."""
    graph = SbomChecker(SBOM_FILE, sbom_spec="spdx3").output_json()["graphValidation"]
    edges = graph["unknownPointers"]["unknownPointerEdges"]
    assert list(edges.items()) == [
        (f"{P}A", [f"{P}M1", f"{P}M2"]),
        (f"{P}F2", [f"{P}M3"]),
    ]
    assert graph["floatingComponents"]["floatingComponentIds"] == [
        f"{P}F{i}" for i in range(1, 6)
    ]


@pytest.mark.parametrize("output_type", ["print", "html"])
def test_missing_links_sorted(
    capsys: pytest.CaptureFixture[str], output_type: str
) -> None:
    """Text and HTML list the links to missing elements in sorted order."""
    print_output(
        SbomChecker(SBOM_FILE, sbom_spec="spdx3"),
        output_type=output_type,
        output_file=None,
        verbose=True,
    )
    out = capsys.readouterr().out
    positions = [out.index(f"{P}{name}") for name in ("M1", "M2", "M3")]
    assert positions == sorted(positions)


@pytest.mark.parametrize("to_file", [True, False])
def test_json_output_form(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], to_file: bool
) -> None:
    """A file is RFC 8785 canonical; stdout is indented with sorted keys."""
    out_file = tmp_path / "report.json"
    print_output(
        SbomChecker(SBOM_FILE, sbom_spec="spdx3"),
        output_type="json",
        output_file=str(out_file) if to_file else None,
        verbose=False,
    )
    if to_file:
        data = out_file.read_bytes()
        assert data == rfc8785.dumps(json.loads(data))
    else:
        out = capsys.readouterr().out
        assert out == json.dumps(json.loads(out), indent=2, sort_keys=True) + "\n"


def test_validation_messages_json_unset_context_is_null() -> None:
    """Unset context fields are JSON null, not the string "None"."""
    out = get_validation_messages_json(
        [ValidationMessage("unset", ValidationContext())]
    )
    assert out == [
        {"message": "unset", "spdxId": None, "parentId": None, "elementType": None}
    ]
    assert '"spdxId": null' in json.dumps(out)


def test_validation_messages_json_empty_context_is_not_unset() -> None:
    """An empty string is a value, distinct from an unset field."""
    context = ValidationContext(spdx_id="", parent_id=" ")
    out = get_validation_messages_json([ValidationMessage("empty", context)])
    assert out[0]["spdxId"] == ""
    assert out[0]["parentId"] == " "
    assert '"spdxId": ""' in json.dumps(out)


def test_validation_messages_json_element_type_is_plain_name() -> None:
    """elementType is the enum name, not "SpdxElementType.PACKAGE"."""
    out = get_validation_messages_json(
        [
            ValidationMessage(
                "set",
                ValidationContext(
                    spdx_id="SPDXRef-Package",
                    element_type=SpdxElementType.PACKAGE,
                ),
            )
        ]
    )
    assert out[0]["spdxId"] == "SPDXRef-Package"
    assert out[0]["parentId"] is None
    assert out[0]["elementType"] == "PACKAGE"


def test_validation_messages_json_spdx_keywords_are_kept() -> None:
    """SPDX "None" and "NoAssertion" are values, not unset fields."""
    out = get_validation_messages_json(
        [
            ValidationMessage(
                "keyword",
                ValidationContext(spdx_id="None", parent_id="NoAssertion"),
            )
        ]
    )
    assert out[0]["spdxId"] == "None"
    assert out[0]["parentId"] == "NoAssertion"


def test_validation_messages_text_and_html_context() -> None:
    """Text and HTML show PACKAGE and N/A for unset or empty fields."""
    messages = [
        ValidationMessage(
            "set", ValidationContext(element_type=SpdxElementType.PACKAGE)
        ),
        ValidationMessage("empty", ValidationContext(spdx_id="", parent_id=" ")),
    ]
    text = get_validation_messages_text(messages, verbose=True)
    html = get_validation_messages_html(messages, verbose=True)
    for out in (text, html):
        assert "PACKAGE" in out
        assert "SpdxElementType" not in out
        assert "SPDX ID: N/A" in out
        assert "Parent ID: N/A" in out
