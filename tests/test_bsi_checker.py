# SPDX-FileCopyrightText: 2026 SPDX contributors
# SPDX-FileType: SOURCE
# SPDX-License-Identifier: Apache-2.0

"""Tests for the BSI TR-03183-2 conformance checker."""

import json
import os
from pathlib import Path
from unittest import TestCase

import pytest

from ntia_conformance_checker import BSIChecker
from ntia_conformance_checker.bsi_checker import SBOM_FORMAT_LABEL, SBOM_FORMAT_MESSAGE


def _component_names(tuples_list: list[tuple[str, str]]) -> list[str]:
    """
    Extract first element from list of tuples,
    or second if first is None or empty.
    """
    return [
        t[0] if t and t[0] not in (None, "") else (t[1] if t else "")
        for t in tuples_list
    ]


BSI_DATA_DIR = os.path.join(os.path.dirname(__file__), "data", "bsi")


def test_bsichecker_compliant_spdx3() -> None:
    """
    Test that a perfectly formatted BSI SPDX 3 document passes compliance and
    triggers no warnings.
    """
    test_file = os.path.join(BSI_DATA_DIR, "compliant_bsi_spdx3.json")
    if not os.path.exists(test_file):
        pytest.skip(f"Test file {test_file} not found.")

    sbom = BSIChecker(test_file, compliance="bsi", sbom_spec="spdx3")

    # Overall Compliance
    assert sbom.compliant

    # Document Level (Required)
    assert sbom.doc_creator
    assert sbom.doc_timestamp
    assert sbom.doc_uri
    assert sbom.dependency_completeness

    # Component Level (Required) - should be empty lists
    assert not sbom.components_without_names
    assert not sbom.components_without_versions
    assert not sbom.components_without_creators
    assert not sbom.components_without_filenames
    assert not sbom.components_without_concluded_licenses
    assert not sbom.components_without_sha512_hashes
    assert not sbom.components_without_executable_prop
    assert not sbom.components_without_archive_prop
    assert not sbom.components_without_structured_prop

    # Additional/Optional Level (Warnings)
    assert not sbom.components_without_source_code_uris
    assert not sbom.components_without_deployable_uris
    assert not sbom.components_without_unique_identifiers
    assert not sbom.components_without_original_licenses
    assert not sbom.components_without_effective_licenses
    assert not sbom.components_without_source_code_hashes
    assert not sbom.components_without_security_txt
    assert not sbom.components_without_bom_references


def test_bsichecker_missing_creator() -> None:
    """Test that missing a valid BSI Creator (email/URL) fails compliance."""
    test_file = os.path.join(BSI_DATA_DIR, "missing_bsi_creator.json")
    if not os.path.exists(test_file):
        pytest.skip(f"Test file {test_file} not found.")

    sbom = BSIChecker(test_file, compliance="bsi", sbom_spec="spdx3")

    assert not sbom.compliant
    TestCase().assertCountEqual(
        _component_names(sbom.components_without_creators), ["example-component"]
    )


def test_bsichecker_missing_sha512_hash() -> None:
    """Test that a component using SHA-256 instead of SHA-512 fails compliance."""
    test_file = os.path.join(BSI_DATA_DIR, "missing_sha512_hash.json")
    if not os.path.exists(test_file):
        pytest.skip(f"Test file {test_file} not found.")

    sbom = BSIChecker(test_file, compliance="bsi", sbom_spec="spdx3")

    assert not sbom.compliant
    TestCase().assertCountEqual(
        _component_names(sbom.components_without_sha512_hashes), ["example-component"]
    )


def test_bsichecker_missing_structured_property() -> None:
    """Test that a component missing both 'container' and 'firmware' fails compliance."""
    test_file = os.path.join(BSI_DATA_DIR, "missing_structured_property.json")
    if not os.path.exists(test_file):
        pytest.skip(f"Test file {test_file} not found.")

    sbom = BSIChecker(test_file, compliance="bsi", sbom_spec="spdx3")

    assert not sbom.compliant
    TestCase().assertCountEqual(
        _component_names(sbom.components_without_structured_prop), ["example-component"]
    )


@pytest.mark.parametrize(
    ("distribution_file", "missing"),
    [
        ("named", False),
        ("unnamed", True),
        ("absent", False),  # logical component, §3.2.2
        ("none", False),  # NoneElement: stated to have no file
        ("undefined", True),  # linked, but the file is not in the SBOM
        ("not a file", True),  # linked to the package itself
        ("no assertion", True),
        ("absent, archive package", True),  # states it is a file, §3.2.1
        ("absent, also an executable", True),
    ],
)
def test_bsichecker_distribution_filename(
    tmp_path: Path, distribution_file: str, missing: bool
) -> None:
    """A linked distribution file needs a name; no link at all is skipped."""
    file_id = "https://example.com/spdx/file-01"
    sbom_json = json.loads(
        Path(BSI_DATA_DIR, "compliant_bsi_spdx3.json").read_text(encoding="utf-8")
    )
    graph = sbom_json["@graph"]
    link = next(o for o in graph if file_id in o.get("to", []))
    if distribution_file == "unnamed":
        next(o for o in graph if o.get("spdxId") == file_id).pop("name")
    if distribution_file.startswith("absent"):
        graph[:] = [
            o
            for o in graph
            if o.get("spdxId") != file_id and file_id not in o.get("to", [])
        ]
    if distribution_file == "undefined":
        graph.remove(next(o for o in graph if o.get("spdxId") == file_id))
    retarget = {
        "none": "https://spdx.org/rdf/3.0.1/terms/Core/NoneElement",
        "no assertion": "https://spdx.org/rdf/3.0.1/terms/Core/NoAssertionElement",
        "not a file": link["from"],
    }
    if distribution_file in retarget:
        link["to"] = [retarget[distribution_file]]
    if distribution_file == "absent, archive package":
        package = next(o for o in graph if o.get("spdxId") == link["from"])
        package["software_primaryPurpose"] = "archive"
    if distribution_file == "absent, also an executable":
        package = next(o for o in graph if o.get("spdxId") == link["from"])
        package["software_additionalPurpose"] = ["executable"]
    test_file = tmp_path / "sbom.json"
    test_file.write_text(json.dumps(sbom_json), encoding="utf-8")

    sbom = BSIChecker(str(test_file), compliance="bsi", sbom_spec="spdx3")

    assert _component_names(sbom.components_without_filenames) == (
        ["example-component"] if missing else []
    )
    assert sbom.compliant is not missing
    logical = distribution_file in ("absent", "none")
    assert _component_names(sbom.components_without_distribution_files) == (
        ["example-component"] if logical else []
    )
    messages = [m.validation_message for m in sbom.conformance_messages]
    assert any("treated as logical components" in m for m in messages) is logical


def test_bsichecker_missing_concluded_license() -> None:
    """Test that a component missing a concluded license expression fails compliance."""
    test_file = os.path.join(BSI_DATA_DIR, "missing_concluded_license.json")
    if not os.path.exists(test_file):
        pytest.skip(f"Test file {test_file} not found.")

    sbom = BSIChecker(test_file, compliance="bsi", sbom_spec="spdx3")

    assert not sbom.compliant
    TestCase().assertCountEqual(
        _component_names(sbom.components_without_concluded_licenses),
        ["example-component"],
    )


def test_bsichecker_missing_sbom_uri() -> None:
    """Test that a document without a valid SBOM URI fails compliance."""
    test_file = os.path.join(BSI_DATA_DIR, "missing_sbom_uri.json")
    if not os.path.exists(test_file):
        pytest.skip(f"Test file {test_file} not found.")

    sbom = BSIChecker(test_file, compliance="bsi", sbom_spec="spdx3")

    assert not sbom.doc_uri
    assert not sbom.compliant


def test_bsichecker_missing_optional_warnings() -> None:
    """
    Test that missing Additional/Optional fields correctly populates warning lists
    but DOES NOT fail the overall compliance of the document.
    """
    test_file = os.path.join(BSI_DATA_DIR, "missing_optional_warnings.json")
    if not os.path.exists(test_file):
        pytest.skip(f"Test file {test_file} not found.")

    sbom = BSIChecker(test_file, compliance="bsi", sbom_spec="spdx3")

    # The document MUST still be compliant
    assert sbom.compliant

    # However, all warning lists should have exactly 1 missing package
    TestCase().assertCountEqual(
        _component_names(sbom.components_without_source_code_uris),
        ["example-component"],
    )
    TestCase().assertCountEqual(
        _component_names(sbom.components_without_deployable_uris), ["example-component"]
    )
    TestCase().assertCountEqual(
        _component_names(sbom.components_without_unique_identifiers),
        ["example-component"],
    )
    TestCase().assertCountEqual(
        _component_names(sbom.components_without_original_licenses),
        ["example-component"],
    )
    TestCase().assertCountEqual(
        _component_names(sbom.components_without_effective_licenses),
        ["example-component"],
    )
    TestCase().assertCountEqual(
        _component_names(sbom.components_without_source_code_hashes),
        ["example-component"],
    )
    TestCase().assertCountEqual(
        _component_names(sbom.components_without_security_txt), ["example-component"]
    )
    TestCase().assertCountEqual(
        _component_names(sbom.components_without_bom_references), ["example-component"]
    )


@pytest.mark.parametrize(
    ("expression", "missing"),
    [
        ("noassertion", True),
        ("NONE", False),
        ("NoneLicense", False),
        ("NoAssertionLicense", True),
        (" ", True),
        ("Apache-2.0 OR MIT", False),
    ],
)
def test_bsichecker_blank_license_expression(
    tmp_path: Path, expression: str, missing: bool
) -> None:
    """NOASSERTION license expressions do not count as a license; NONE does."""
    src = Path(BSI_DATA_DIR, "compliant_bsi_spdx3.json")
    sbom_json = json.loads(src.read_text(encoding="utf-8"))
    for obj in sbom_json["@graph"]:
        if obj.get("type") == "simplelicensing_LicenseExpression":
            obj["simplelicensing_licenseExpression"] = expression
    test_file = tmp_path / "sbom.json"
    test_file.write_text(json.dumps(sbom_json), encoding="utf-8")

    sbom = BSIChecker(str(test_file), compliance="bsi", sbom_spec="spdx3")

    assert bool(sbom.components_without_concluded_licenses) is missing
    assert bool(sbom.components_without_original_licenses) is missing


@pytest.mark.parametrize(
    ("completeness", "missing"),
    [
        ([], True),
        ([None], True),
        (["complete", None], True),
        (["complete"], False),
    ],
)
def test_bsichecker_dependency_completeness(
    tmp_path: Path, completeness: list[str | None], missing: bool
) -> None:
    """A component needs dependency relationships, all with completeness."""
    sbom_json = json.loads(
        Path(BSI_DATA_DIR, "compliant_bsi_spdx3.json").read_text(encoding="utf-8")
    )
    graph = [o for o in sbom_json["@graph"] if o.get("relationshipType") != "dependsOn"]
    graph += [
        {
            "type": "Relationship",
            "spdxId": f"https://example.com/spdx/rel-dep-{i}",
            "creationInfo": "_:creationinfo",
            "from": "https://example.com/spdx/package-01",
            "relationshipType": "dependsOn",
            "to": ["NoneElement"],
            **({"completeness": c} if c else {}),
        }
        for i, c in enumerate(completeness)
    ]
    sbom_json["@graph"] = graph
    test_file = tmp_path / "sbom.json"
    test_file.write_text(json.dumps(sbom_json), encoding="utf-8")

    sbom = BSIChecker(str(test_file), compliance="bsi", sbom_spec="spdx3")

    assert bool(sbom.components_without_dependency_completeness) is missing
    assert sbom.compliant is not missing


@pytest.mark.parametrize(
    ("sbom_spec", "path", "accepted"),
    [
        ("spdx3", "bsi/compliant_bsi_spdx3.json", True),
        ("spdx2", "no_elements_missing/SPDXJSONExample-v2.3.spdx.json", False),
        ("spdx2", "no_elements_missing/SPDXTagExample-v2.3.spdx", False),
    ],
)
def test_bsichecker_sbom_format(
    sbom_spec: str, path: str, accepted: bool, capsys: pytest.CaptureFixture[str]
) -> None:
    """BSI TR-03183-2 v2.1.0 §4 "SBOM formats" accepts SPDX 3.0.1+ only."""
    data_dir = Path(__file__).parent / "data"
    sbom = BSIChecker(str(data_dir / path), compliance="bsi", sbom_spec=sbom_spec)
    sbom.print_table_output()
    messages = [m["message"] for m in sbom.output_json()["conformanceMessages"]]

    assert sbom.compliant is accepted
    assert sbom.table_elements[0] == (SBOM_FORMAT_LABEL, accepted)
    assert (SBOM_FORMAT_MESSAGE in messages) is not accepted
    assert (SBOM_FORMAT_MESSAGE in capsys.readouterr().out) is not accepted
    if not accepted:
        assert len(sbom.table_elements) == 1
        assert not sbom.all_components_without_info


@pytest.mark.parametrize(
    ("spec_version", "accepted"),
    [("3.0.1", True), ("3.1.0", True), ("3.0.0", False)],
)
def test_bsichecker_spdx3_spec_version(
    tmp_path: Path, spec_version: str, accepted: bool
) -> None:
    """§4 "SBOM formats" needs SPDX 3.0.1 or higher, read from specVersion."""
    source = Path(__file__).parent / "data" / "bsi" / "compliant_bsi_spdx3.json"
    doc = json.loads(source.read_text(encoding="utf-8"))
    for element in doc["@graph"]:
        if element.get("type") == "CreationInfo":
            element["specVersion"] = spec_version
    path = tmp_path / "sbom.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    sbom = BSIChecker(str(path), compliance="bsi", sbom_spec="spdx3")

    assert sbom.table_elements[0] == (SBOM_FORMAT_LABEL, accepted)
    assert sbom.compliant is accepted
