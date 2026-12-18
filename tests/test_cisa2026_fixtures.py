# SPDX-FileCopyrightText: 2026 SPDX contributors
# SPDX-FileType: SOURCE
# SPDX-License-Identifier: Apache-2.0

"""Generated SBOMs for the CISA 2026 Minimum Elements.

Each variant is a baseline file plus one edit, made while the test runs.
"""

import copy
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from spdx_tools.spdx.parser.parse_anything import parse_file
from spdx_tools.spdx.validation.document_validator import (
    validate_full_spdx_document,
)

from ntia_conformance_checker.sbom_checker import SbomChecker
from ntia_conformance_checker.spdx3_utils import parse_spdx3_file, validate_spdx3_data

Sbom = dict[str, Any]
Edit = Callable[[Sbom], None]

DATA = Path(__file__).parent / "data" / "cisa2026"
PARSER = "example-json-parser"
TOOL = "Tool: ExampleSbomGenerator"


def _package2(sbom: Sbom) -> Sbom:
    return next(p for p in sbom["packages"] if p["name"] == PARSER)


def _package3(sbom: Sbom) -> Sbom:
    return next(
        e
        for e in sbom["@graph"]
        if e["type"] == "software_Package" and e["name"] == PARSER
    )


def _remove3(sbom: Sbom, drop: Callable[[Sbom], bool]) -> None:
    kept = [e for e in sbom["@graph"] if not drop(e)]
    assert len(kept) == len(sbom["@graph"]) - 1
    sbom["@graph"] = kept


def _no_tool2(sbom: Sbom) -> None:
    sbom["creationInfo"]["creators"].remove(f"{TOOL}-1.4.2")


def _no_tool_version2(sbom: Sbom) -> None:
    creators = sbom["creationInfo"]["creators"]
    creators[creators.index(f"{TOOL}-1.4.2")] = TOOL


def _no_producer2(sbom: Sbom) -> None:
    del _package2(sbom)["originator"]


def _producer_noassertion2(sbom: Sbom) -> None:
    _package2(sbom)["originator"] = "NOASSERTION"


def _no_hash2(sbom: Sbom) -> None:
    del _package2(sbom)["checksums"]


def _no_tool3(sbom: Sbom) -> None:
    info = next(e for e in sbom["@graph"] if e["type"] == "CreationInfo")
    del info["createdUsing"]
    _remove3(sbom, lambda e: e["type"] == "Tool")


def _no_producer3(sbom: Sbom) -> None:
    del _package3(sbom)["originatedBy"]


def _no_hash3(sbom: Sbom) -> None:
    del _package3(sbom)["verifiedUsing"]


def _concluded_license_only3(sbom: Sbom) -> None:
    package_id = _package3(sbom)["spdxId"]
    _remove3(
        sbom,
        lambda e: (
            e.get("relationshipType") == "hasDeclaredLicense"
            and e["from"] == package_id
        ),
    )


SPDX2_EDITS: dict[str, Edit] = {
    "sbom_tool_absent": _no_tool2,
    "sbom_tool_version_absent": _no_tool_version2,
    "component_producer_absent": _no_producer2,
    "component_producer_noassertion": _producer_noassertion2,
    "component_hash_absent": _no_hash2,
}
SPDX3_EDITS: dict[str, Edit] = {
    "sbom_tool_absent": _no_tool3,
    "component_producer_absent": _no_producer3,
    "component_hash_absent": _no_hash3,
    "component_license_concluded_only": _concluded_license_only3,
}


def _generate(spec: str, edit: Edit, out: Path) -> str:
    baseline = json.loads((DATA / f"baseline_{spec}.json").read_text("utf-8"))
    sbom = copy.deepcopy(baseline)
    edit(sbom)
    assert sbom != baseline
    path = out / f"sbom_{spec}.json"
    path.write_text(json.dumps(sbom), encoding="utf-8")
    return str(path)


@pytest.mark.parametrize("name", SPDX2_EDITS)
def test_spdx2_variant_is_valid(name: str, tmp_path: Path) -> None:
    """Each SPDX 2 variant stays valid and NTIA conformant."""
    path = _generate("spdx2", SPDX2_EDITS[name], tmp_path)
    assert not validate_full_spdx_document(parse_file(path))
    assert SbomChecker(path, sbom_spec="spdx2").compliant


@pytest.mark.parametrize("name", SPDX3_EDITS)
def test_spdx3_variant_is_valid(name: str, tmp_path: Path) -> None:
    """Each SPDX 3 variant stays valid and NTIA conformant."""
    path = _generate("spdx3", SPDX3_EDITS[name], tmp_path)
    object_set, _ = parse_spdx3_file(path)
    assert object_set is not None
    document, messages = validate_spdx3_data(object_set)
    assert document is not None
    assert not messages
    assert SbomChecker(path, sbom_spec="spdx3").compliant
