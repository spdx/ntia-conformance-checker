# SPDX-FileCopyrightText: 2026-present SPDX contributors
# SPDX-FileType: SOURCE
# SPDX-License-Identifier: Apache-2.0

"""Tests for choosing which identifier types count as a component ID."""

import json
import sys
from pathlib import Path
from typing import Any

import pytest

from ntia_conformance_checker import SbomChecker
from ntia_conformance_checker.cli_utils import get_parsed_args

_DATA = Path(__file__).parent / "data" / "cisa2026"

# type -> SPDX 2.3 externalRef (category, type, locator)
_SPDX2_REFS = {
    "purl": ("PACKAGE-MANAGER", "purl", "pkg:pypi/a@1"),
    "cpe22": ("SECURITY", "cpe22Type", "cpe:/a:a:a:1"),
    "cpe23": ("SECURITY", "cpe23Type", "cpe:2.3:a:a:a:1:*:*:*:*:*:*:*"),
    "swid": ("SECURITY", "swid", "swid:a"),
    "swhid": ("PERSISTENT-ID", "swh", "swh:1:cnt:" + "a" * 40),
    "gitoid": ("PERSISTENT-ID", "gitoid", "gitoid:blob:sha1:" + "a" * 40),
}


def _external_identifier(id_type: str) -> dict[str, Any]:
    return {
        "externalIdentifier": [
            {
                "type": "ExternalIdentifier",
                "externalIdentifierType": id_type,
                "identifier": "x",
            }
        ]
    }


def _content_identifier(id_type: str) -> dict[str, Any]:
    return {
        "software_contentIdentifier": [
            {
                "type": "software_ContentIdentifier",
                "software_contentIdentifierType": id_type,
                "software_contentIdentifierValue": "x:y",
            }
        ]
    }


_SPDX3_PROPERTIES = [
    ("purl", _external_identifier("packageUrl")),
    ("purl", {"software_packageUrl": "pkg:pypi/a@1"}),
    ("cpe22", _external_identifier("cpe22")),
    ("cpe23", _external_identifier("cpe23")),
    ("swid", _external_identifier("swid")),
    ("swhid", _external_identifier("swhid")),
    ("swhid", _content_identifier("swhid")),
    ("gitoid", _external_identifier("gitoid")),
    ("gitoid", _content_identifier("gitoid")),
]


def _write(tmp_path: Path, name: str, data: dict[str, Any]) -> str:
    path = tmp_path / name
    path.write_text(json.dumps(data), encoding="utf-8")
    return str(path)


def _spdx2(tmp_path: Path, ref: tuple[str, str, str] | None) -> tuple[str, str]:
    """Write the SPDX 2.3 baseline with only ``ref`` on its first package."""
    data = json.loads((_DATA / "baseline_spdx2.json").read_text("utf-8"))
    for package in data["packages"]:
        package.pop("externalRefs", None)
    target = data["packages"][0]
    if ref:
        target["externalRefs"] = [
            dict(zip(("referenceCategory", "referenceType", "referenceLocator"), ref))
        ]
    return _write(tmp_path, "sbom.spdx.json", data), target["name"]


def _spdx3(tmp_path: Path, properties: dict[str, Any]) -> tuple[str, str]:
    """Write the SPDX 3.0.1 baseline with only ``properties`` on its first package."""
    data = json.loads((_DATA / "baseline_spdx3.json").read_text("utf-8"))
    packages = [e for e in data["@graph"] if e["type"] == "software_Package"]
    for package in packages:
        for key in (
            "externalIdentifier",
            "software_contentIdentifier",
            "software_packageUrl",
        ):
            package.pop(key, None)
    packages[0].update(properties)
    return _write(tmp_path, "sbom.spdx3.json", data), packages[0]["name"]


def _missing(file: str, sbom_spec: str, types: list[str] | None) -> set[str]:
    checker = SbomChecker(file, sbom_spec=sbom_spec, component_id_types=types)
    assert not checker.parsing_errors
    return {name for name, _ in checker.components_without_identifiers}


@pytest.mark.parametrize("id_type", sorted(_SPDX2_REFS))
def test_spdx2_identifier_types(tmp_path: Path, id_type: str) -> None:
    """Each SPDX 2.3 external reference type counts only as itself."""
    file, name = _spdx2(tmp_path, _SPDX2_REFS[id_type])
    other = "cpe23" if id_type != "cpe23" else "purl"

    assert name not in _missing(file, "spdx2", [id_type])
    assert name in _missing(file, "spdx2", [other])


@pytest.mark.parametrize(("id_type", "properties"), _SPDX3_PROPERTIES)
def test_spdx3_identifier_types(
    tmp_path: Path, id_type: str, properties: dict[str, Any]
) -> None:
    """Each SPDX 3.0.1 identifier property counts only as its own type."""
    file, name = _spdx3(tmp_path, properties)
    other = "cpe23" if id_type != "cpe23" else "purl"

    assert name not in _missing(file, "spdx3", [id_type])
    assert name in _missing(file, "spdx3", [other])


@pytest.mark.parametrize(
    ("builder", "sbom_spec"), [(_spdx2, "spdx2"), (_spdx3, "spdx3")]
)
def test_default_and_common(tmp_path: Path, builder: Any, sbom_spec: str) -> None:
    """The SPDX ID passes by default, but is not a common software ID."""
    file, name = builder(tmp_path, None if sbom_spec == "spdx2" else {})

    assert name not in _missing(file, sbom_spec, None)
    assert name not in _missing(file, sbom_spec, ["spdxid"])
    assert name in _missing(file, sbom_spec, ["common"])


@pytest.mark.parametrize("compliance", ["ntia", "fsct3-min"])
def test_missing_identifier_fails_compliance(tmp_path: Path, compliance: str) -> None:
    """A missing accepted identifier makes the SBOM non-conformant."""
    file, _ = _spdx2(tmp_path, None)

    checker = SbomChecker(file, compliance=compliance, component_id_types=["common"])

    assert not checker.compliant
    assert dict(checker.table_elements)["All component identifiers provided?"] is False


@pytest.mark.parametrize("types", [[], ["uuid"], [""]])
def test_invalid_types(tmp_path: Path, types: list[str]) -> None:
    """Unknown or empty type lists are rejected."""
    file, _ = _spdx2(tmp_path, None)

    with pytest.raises(ValueError, match="component ID type"):
        SbomChecker(file, component_id_types=types)


def test_bsi_rejects_types(tmp_path: Path) -> None:
    """BSI has its own identifier check."""
    file, _ = _spdx2(tmp_path, None)

    with pytest.raises(ValueError, match="bsi"):
        SbomChecker(file, compliance="bsi", component_id_types=["purl"])


def test_cli_option(monkeypatch: pytest.MonkeyPatch) -> None:
    """The CLI option is comma-separated and ignores case and spaces."""
    monkeypatch.setattr(
        sys, "argv", ["sbomcheck", "--component-id-types", "PURL, cpe23", "f"]
    )
    assert get_parsed_args().component_id_types == {"purl", "cpe23"}


@pytest.mark.parametrize(
    "options",
    [["--component-id-types", "uuid"], ["--component-id-types", "purl", "-c", "bsi"]],
)
def test_cli_rejects(monkeypatch: pytest.MonkeyPatch, options: list[str]) -> None:
    """Invalid CLI use is a usage error."""
    monkeypatch.setattr(sys, "argv", ["sbomcheck", *options, "f"])

    with pytest.raises(SystemExit) as error:
        get_parsed_args()

    assert error.value.code == 2
