# SPDX-FileCopyrightText: 2026-present SPDX contributors
# SPDX-FileType: SOURCE
# SPDX-License-Identifier: Apache-2.0

"""Tests for the accessors that rule probes read checker results through."""

from __future__ import annotations

from pathlib import Path

import pytest

from ntia_conformance_checker import BSIChecker, registry
from ntia_conformance_checker.fsct_checker import FSCT3Checker
from ntia_conformance_checker.model import COMPONENT_ELEMENT_IDS, DOCUMENT_ELEMENT_IDS
from ntia_conformance_checker.ntia_checker import NTIAChecker
from ntia_conformance_checker.probes import CheckerProtocol, lookup

DATA = Path(__file__).parent / "data"
SPDX2 = "no_elements_missing/SPDXJSONExample-v2.3.spdx.json"
COMPONENT_IDS = {
    "name",
    "version",
    "unique_identifier",
    "supplier",
    "concluded_license",
    "copyright_notice",
}
DOCUMENT_IDS = {
    "author",
    "timestamp",
    "spec_version",
    "dependency_relationship",
    "sbom_type",
}


CHECKERS: dict[str, type[NTIAChecker] | type[FSCT3Checker]] = {
    "ntia": NTIAChecker,
    "fsct3": FSCT3Checker,
}


def _checker(path: str, spec_id: str = "fsct3") -> CheckerProtocol:
    """A checker, typed as the protocol that probes rely on."""
    sbom_spec = "spdx3" if path.startswith("spdx3/") else "spdx2"
    return CHECKERS[spec_id](str(DATA / path), sbom_spec=sbom_spec)


# file -> (component elements with a component missing it, document elements
# the document does not have)
CASES: dict[str, tuple[set[str], set[str]]] = {
    "spdx3/no_elements_missing.json": (set(), set()),
    "spdx3/missing_supplier_name.json": ({"supplier"}, set()),
    "spdx3/missing_version.json": ({"version"}, set()),
    "spdx3/has_no_sbom.json": (
        {"version", "supplier", "copyright_notice"},
        {"sbom_type"},
    ),
    SPDX2: (set(), {"sbom_type"}),  # SPDX 2 has no SBOM type
}


@pytest.mark.parametrize("path", CASES)
def test_accessors(path: str) -> None:
    """The accessors give what the checker found for each element."""
    checker = _checker(path)
    missing, absent = CASES[path]
    assert {e for e in COMPONENT_IDS if checker.components_without(e)} == missing
    assert {e for e in DOCUMENT_IDS if not checker.document_has(e)} == absent


@pytest.mark.parametrize(
    "content",
    ["not an SBOM", '{"@context": "x", "@graph": []}'],
    ids=["unparsed", "no component"],
)
def test_accessors_without_results(tmp_path: Path, content: str) -> None:
    """With nothing evaluated, no component is listed and no element found."""
    path = tmp_path / "sbom.json"
    path.write_text(content, encoding="utf-8")
    checker = FSCT3Checker(str(path), sbom_spec="spdx3")
    assert not checker.components_evaluated
    assert not any(checker.components_without(e) for e in COMPONENT_IDS)
    assert not any(checker.document_has(e) for e in DOCUMENT_IDS)


def test_components_without_is_a_copy() -> None:
    """Changing the result does not change the checker's own list."""
    checker = _checker("spdx3/missing_supplier_name.json")
    checker.components_without("supplier").clear()
    assert checker.components_without("supplier")


def test_accessors_follow_subclass_results() -> None:
    """A checker's own lists are used, such as the BSI license check."""
    checker = BSIChecker(
        str(DATA / "bsi" / "missing_concluded_license.json"), sbom_spec="spdx3"
    )
    assert checker.components_without("concluded_license") == (
        checker.components_without_concluded_licenses
    )
    assert checker.components_without_concluded_licenses


@pytest.mark.parametrize(
    "element_id",
    sorted((COMPONENT_ELEMENT_IDS - COMPONENT_IDS) | DOCUMENT_IDS | {"unknown"}),
)
def test_components_without_unevaluated(element_id: str) -> None:
    """An element id that is not an evaluated component element is an error."""
    with pytest.raises(ValueError, match="Cannot evaluate component element"):
        _checker(SPDX2).components_without(element_id)


@pytest.mark.parametrize(
    "element_id",
    sorted((DOCUMENT_ELEMENT_IDS - DOCUMENT_IDS) | COMPONENT_IDS | {"unknown"}),
)
def test_document_has_unevaluated(element_id: str) -> None:
    """An element id that is not an evaluated document element is an error."""
    with pytest.raises(ValueError, match="Cannot evaluate document element"):
        _checker(SPDX2).document_has(element_id)


@pytest.mark.parametrize("spec_id", registry.spec_ids())
@pytest.mark.parametrize("path", CASES)
def test_active_rule_probes_run(spec_id: str, path: str) -> None:
    """Every active rule of a spec can be evaluated, and its probe reports
    what the accessors give."""
    checker = _checker(path, spec_id)
    for rule in registry.get_spec(spec_id).active_rules():
        assert rule.probe is not None
        findings = list(lookup(rule.probe.name)(checker, **rule.probe.params))
        if rule.element_id in COMPONENT_IDS:
            found = [(f.component_name, f.component_id) for f in findings]
            assert found == checker.components_without(rule.element_id)
        else:
            assert bool(findings) is not checker.document_has(rule.element_id)
