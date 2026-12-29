# SPDX-FileCopyrightText: 2026-present SPDX contributors
# SPDX-FileType: SOURCE
# SPDX-License-Identifier: Apache-2.0

"""Tests for finding the lines that define elements."""

from pathlib import Path

import pytest

from ntia_conformance_checker.line_index import find_element_lines

DATA = Path(__file__).parent / "data"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ('{\n"SPDXID" : "a",\n"@id":"b"}', {"a": 2, "b": 3}),
        ('{"spdxId":\t"http:\\/\\/x\\u0041"}', {"http://xA": 1}),
        ("SPDXID: a\r\n- SPDXID: 'b'\r\n  SPDXID: \"c\"\n", {"a": 1, "b": 2, "c": 3}),
        ("\ufeffSPDXID: a", {"a": 1}),
        ("<x>\n <SPDXID> a </SPDXID>", {"a": 2}),
        ("x\ry\nSPDXID: a", {"a": 2}),  # A lone CR does not end a line.
        # Not certain which element or line is meant.
        ('{"SPDXID": "a", "x": {"SPDXID": "b"}}', {}),
        ("SPDXID: a\nSPDXID: a\nSPDXID: b", {"b": 3}),
        # A blank node beside the element does not make it uncertain.
        ('{"spdxId": "a", "creationInfo": {"@id": "_:c"}}', {"a": 1}),
        # References and other text.
        ('"comment": "\\"SPDXID\\": \\"a\\""', {}),
        ('"from": "a"\nPackageComment: SPDXID: a', {}),
        ('"SPDXID": "\\q"', {}),
        ('"SPDXID": ""', {}),
        ("", {}),
    ],
)
def test_find_element_lines(
    tmp_path: Path, text: str, expected: dict[str, int]
) -> None:
    """Each element has the only line that defines it, or is left out."""
    file = tmp_path / "sbom"
    file.write_bytes(text.encode())
    assert find_element_lines(str(file)) == expected


def test_not_utf8(tmp_path: Path) -> None:
    """Other bytes do not hide the lines."""
    file = tmp_path / "sbom"
    file.write_bytes(b"\xff\nSPDXID: a")
    assert find_element_lines(str(file)) == {"a": 2}


@pytest.mark.parametrize("start", ["<SPDXID>", '"SPDXID":', "SPDXID:", "- "])
def test_long_line(tmp_path: Path, start: str) -> None:
    """Time grows with the length of a line only; else this takes hours."""
    file = tmp_path / "sbom"
    file.write_text(start + " " * 100_000 + "x y\n", encoding="utf-8")
    assert not find_element_lines(str(file))


@pytest.mark.parametrize("name", ["none", "no\0file"])
def test_unreadable_file(tmp_path: Path, name: str) -> None:
    """A file that cannot be read has no lines."""
    assert not find_element_lines(str(tmp_path / name))


@pytest.mark.parametrize(
    "name",
    [
        "SPDXJSONExample-v2.3.spdx.json",
        "SPDXTagExample-v2.3.spdx",
        "SPDXYAMLExample-v2.3.spdx.yaml",
        "SPDXXMLExample-v2.3.spdx.xml",
    ],
)
def test_serializations(name: str) -> None:
    """Every SPDX 2 serialization but RDF/XML gives the lines of its packages."""
    file = DATA / "missing_supplier_name" / name
    lines = find_element_lines(str(file))
    text = file.read_text(encoding="utf-8").splitlines()
    for element in ("SPDXRef-Package", "SPDXRef-Saxon"):
        assert element in text[lines[element] - 1]
