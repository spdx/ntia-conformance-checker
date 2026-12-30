# SPDX-FileCopyrightText: 2026-present SPDX contributors
# SPDX-FileType: SOURCE
# SPDX-License-Identifier: Apache-2.0

"""Tests for the SARIF report.

Clause numbers are those of SARIF 2.1.0 incorporating Errata 01.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import pytest
from spdx_tools.spdx.validation.validation_message import (
    ValidationContext,
    ValidationMessage,
)

from ntia_conformance_checker import (
    BaseChecker,
    RuleBasedChecker,
    SbomChecker,
    main,
)
from ntia_conformance_checker.cli_utils import print_output
from ntia_conformance_checker.registry import get_spec
from ntia_conformance_checker.spec import SpecMaturity, SpecTaxonomies

DATA = Path(__file__).parent / "data"
SPDX2 = "no_elements_missing/SPDXJSONExample-v2.3.spdx.json"
SPDX3 = "spdx3/no_elements_missing.json"
NO_SUPPLIER2 = "missing_supplier_name/SPDXJSONExample-v2.3.spdx.json"
NO_SUPPLIER3 = "spdx3/missing_supplier_name.json"
NO_SHA512 = "bsi/missing_sha512_hash.json"
BSI_OK = "bsi/compliant_bsi_spdx3.json"
UNORDERED = "graph_connectivity/unordered_output/unordered_output_spdx3.json"
RDF = "missing_supplier_name/SPDXRdfExample-v2.3.spdx.rdf.xml"
SUPPLIER_RULE = "BOM-NTIA2021-DF-001"

POSIX_ONLY = pytest.mark.skipif(os.name == "nt", reason="Not possible on Windows")

UNCHECKED = ("out-of-scope", "not-checked")


def _check(path: str, compliance: str) -> BaseChecker:
    """Check a file under ``tests/data``."""
    sbom_spec = "spdx3" if path.startswith("bsi") or "spdx3" in path else "spdx2"
    checker: BaseChecker = SbomChecker(
        str(DATA / path), compliance=compliance, sbom_spec=sbom_spec
    )
    return checker


def _check_rules(path: str, compliance: str) -> RuleBasedChecker:
    """Check a file under ``tests/data`` with a rule-based checker."""
    checker = _check(path, compliance)
    assert isinstance(checker, RuleBasedChecker)
    return checker


def _run(checker: BaseChecker, embed_sbom: bool = False) -> dict[str, Any]:
    """Get the only run of a log, after checks that hold for every log."""
    log = checker.output_sarif(embed_sbom=embed_sbom)
    assert list(log) == ["version", "$schema", "runs"]
    assert log["version"] == "2.1.0"
    run: dict[str, Any] = json.loads(json.dumps(log))["runs"][0]
    rules = run["tool"]["driver"]["rules"]
    for result in run["results"]:
        assert rules[result["ruleIndex"]]["id"] == result["ruleId"]
        # Tools that do not read "kind" show every result as a problem.
        assert result["kind"] == "fail"
        assert result["level"] in ("error", "warning", "note")
    prints = [
        result["partialFingerprints"]["primaryLocationLineHash"]
        for result in run["results"]
    ]
    assert len(set(prints)) == len(prints)
    assert run["properties"]["conformant"] is checker.compliant
    if checker.compliant:
        failures = {"spdx.not-conformant", "spdx.unreadable-sbom"}
        assert not failures & {result["ruleId"] for result in run["results"]}
    else:
        assert "error" in {result["level"] for result in run["results"]}
    return run


@pytest.mark.parametrize("standard", ["ntia", "fsct3"])
@pytest.mark.parametrize("path", [SPDX2, SPDX3, NO_SUPPLIER2, NO_SUPPLIER3])
def test_rules_and_results(standard: str, path: str) -> None:
    """Rules are those of the spec; results agree with ``rule_results()``."""
    checker = _check_rules(path, standard)
    run = _run(checker)
    outcomes = checker.rule_results()
    spec = checker.spec
    rules = {rule["id"]: rule for rule in run["tool"]["driver"]["rules"]}

    assert run["properties"]["complianceStandard"] == standard
    assert run["properties"]["maturityTarget"] == 0
    assert run["properties"]["sbomName"] == checker.sbom_name
    assert run["properties"]["componentsEvaluated"] == checker.components_evaluated
    assert run["properties"]["ruleOutcomes"] == {
        rule_id: result.outcome for rule_id, result in outcomes.items()
    }
    (taxonomy,) = run["taxonomies"]
    assert run["tool"]["driver"]["supportedTaxonomies"] == [
        {"name": taxonomy["name"], "guid": taxonomy["guid"]}
    ]
    taxa = {taxon["id"]: taxon["guid"] for taxon in taxonomy["taxa"]}
    assert len(set(taxa.values())) == len(taxa)
    for rule in spec.emitted_rules():
        rule_id = spec.rule_id(rule)
        assert rules[rule_id]["defaultConfiguration"] == {
            "enabled": outcomes[rule_id].outcome not in UNCHECKED,
            "level": spec.severity(rule),
        }
        assert rules[rule_id]["helpUri"] == spec.rule_uri(rule)
        assert rules[rule_id]["name"] == spec.report_name(rule)
        assert rules[rule_id]["properties"]["elementId"] == rule.element_id
        full = rules[rule_id]["fullDescription"]["text"]
        assert f" This is a {rule.provision} of " in full
        (relationship,) = rules[rule_id]["relationships"]
        assert relationship["kinds"] == ["superset"]
        # §3.52.2: a reference needs a GUID or an index.
        assert relationship["target"] == {
            "id": rule.spec_category,
            "guid": taxa[rule.spec_category],
            "toolComponent": {"name": taxonomy["name"], "guid": taxonomy["guid"]},
        }
        assert ("did not check it" in full) == (outcomes[rule_id].outcome in UNCHECKED)
        assert ("does not cover" in full) == (
            rule.element_id == "dependency_relationship"
        )

        kinds = [r["kind"] for r in run["results"] if r["ruleId"] == rule_id]
        expected: dict[str, list[str]] = {
            "present": [],
            "missing": ["fail"] * len(outcomes[rule_id].findings),
            "out-of-scope": [],
            "not-checked": [],
        }
        assert kinds == expected[outcomes[rule_id].outcome]


@pytest.mark.parametrize(
    ("path", "rule_id", "element", "level"),
    [
        (NO_SUPPLIER2, SUPPLIER_RULE, True, "error"),
        (SPDX2, "BOM-FSCT2024-META-003", False, "warning"),
    ],
)
def test_fail_result(
    monkeypatch: pytest.MonkeyPatch,
    path: str,
    rule_id: str,
    element: bool,
    level: str,
) -> None:
    """A finding has the level of its rule and is located in the file."""
    monkeypatch.chdir(DATA)
    checker = _check_rules(path, "ntia" if "NTIA" in rule_id else "fsct3")
    finding = checker.rule_results()[rule_id].findings[0]
    result = next(r for r in _run(checker)["results"] if r["ruleId"] == rule_id)
    assert result["level"] == level
    (location,) = result["locations"]
    assert location["physicalLocation"]["artifactLocation"] == {
        "uri": path,
        "uriBaseId": "%SRCROOT%",
        "index": 0,
    }
    if element:
        (logical,) = location["logicalLocations"]
        assert logical == {
            "name": finding.component_id,
            "kind": "package",
            "properties": {"elementName": finding.component_name},
        }
        assert finding.component_name in result["message"]["text"]
    else:
        assert "logicalLocations" not in location
        assert result["message"]["text"].startswith("The SBOM document is missing ")


@pytest.mark.parametrize(
    ("changes", "levels"),
    [
        ({"provision": "recommendation"}, {"warning"}),
        ({"provision": "permission"}, set()),
        ({"sbom_specs": ("spdx3",)}, set()),
    ],
)
def test_other_outcomes(changes: dict[str, Any], levels: set[str]) -> None:
    """Only a missing requirement or recommendation is a problem."""
    spec = get_spec("ntia")
    rule = spec.rules[0]
    if "provision" in changes:
        rule = replace(rule, **changes)
        changes = {}
    spec = replace(spec, rules=(rule,), **changes)
    run = _run(RuleBasedChecker(str(DATA / NO_SUPPLIER2), compliance=spec))
    results = [r for r in run["results"] if r["ruleId"] == SUPPLIER_RULE]
    assert {r["level"] for r in results} == levels


@pytest.mark.parametrize("maturity", [0, 1])
def test_rule_above_the_baseline(maturity: int) -> None:
    """The run enables a rule that is off by default (§3.20.5, §3.50.1)."""
    spec = get_spec("ntia")
    rule = replace(spec.rules[0], maturity=1, check_limitation="Not all.")
    levels = tuple(SpecMaturity(level=n, id=f"m{n}", title="") for n in (0, 1))
    spec = replace(spec, rules=(spec.rules[1], rule), maturity_levels=levels)
    path = str(DATA / NO_SUPPLIER2)
    checker = RuleBasedChecker(path, False, compliance=spec, maturity=maturity)
    run = _run(checker)
    assert run["properties"]["maturityTarget"] == maturity
    assert run["properties"]["sbomSpec"] == "spdx2"
    rules = run["tool"]["driver"]["rules"]
    index = next(i for i, r in enumerate(rules) if r["id"] == SUPPLIER_RULE)
    assert rules[index]["defaultConfiguration"]["enabled"] is False
    assert ("Not all." in rules[index]["fullDescription"]["text"]) == (maturity == 1)
    skipped, *overrides = run["invocations"][0]["ruleConfigurationOverrides"]
    assert skipped["descriptor"]["id"] == "spdx.validation-message"
    override = {
        "descriptor": {"id": SUPPLIER_RULE, "index": index},
        "configuration": {"enabled": True},
    }
    assert overrides == [override] * maturity


def test_spec_without_taxonomy_and_sbom_without_components(tmp_path: Path) -> None:
    """There is no taxonomy to refer to; the note of a finding is its message."""
    sbom = tmp_path / "sbom.json"
    data = json.loads((DATA / SPDX2).read_text(encoding="utf-8"))
    for key in ("packages", "relationships", "documentDescribes"):
        data.pop(key, None)
    sbom.write_text(json.dumps(data), encoding="utf-8")
    spec = replace(get_spec("ntia"), taxonomies=SpecTaxonomies())
    checker = RuleBasedChecker(str(sbom), compliance=spec)
    (finding,) = checker.rule_results()[SUPPLIER_RULE].findings
    run = _run(checker)
    assert "taxonomies" not in run
    assert "supportedTaxonomies" not in run["tool"]["driver"]
    assert not any(r.get("relationships") for r in run["tool"]["driver"]["rules"])
    texts = [
        r["message"]["text"] for r in run["results"] if r["ruleId"] == SUPPLIER_RULE
    ]
    assert finding.note
    assert texts == [finding.note]


def test_document_problems() -> None:
    """Links to missing elements and floating components are results."""
    checker = _check(UNORDERED, "ntia")
    all_results = _run(checker)["results"]
    pointers = checker.unknown_pointer_edges
    sources = [source for source, targets in pointers.items() for _ in targets]
    floating = list(checker.floating_component_ids)
    assert sources and floating
    for rule_id, level, elements in (
        ("spdx.unknown-pointer", "error", sources),
        ("spdx.floating-component", "warning", floating),
    ):
        results = [r for r in all_results if r["ruleId"] == rule_id]
        assert {r["level"] for r in results} == {level}
        names = [r["locations"][0]["logicalLocations"][0]["name"] for r in results]
        assert sorted(names) == sorted(elements)
        texts = [r["message"]["text"] for r in results]
        assert texts == sorted(texts)
    source, targets = next(iter(pointers.items()))
    text = f"'{source}' links to '{next(iter(targets))}', which the SBOM does not"
    assert any(text in r["message"]["text"] for r in all_results)


@pytest.mark.parametrize("ids", [("a", "b"), (None, "b"), (None, None)])
def test_validation_message(ids: tuple[str | None, str | None]) -> None:
    """A validation message is an error, located at its element or the parent."""
    checker = _check(SPDX2, "ntia")
    context = ValidationContext(spdx_id=ids[0], parent_id=ids[1])
    checker.validation_messages.append(ValidationMessage("Wrong a-b.", context))
    text = "Wrong a-b." + next((f" ({i})" for i in ids if i), "")
    (result,) = (r for r in _run(checker)["results"] if r["message"]["text"] == text)
    assert result["ruleId"] == "spdx.validation-message"
    assert result["level"] == "error"
    logical = result["locations"][0].get("logicalLocations", [])
    assert [place["name"] for place in logical] == [i for i in ids if i][:1]


@pytest.mark.parametrize(
    ("path", "found"),
    [
        (BSI_OK, []),
        (NO_SHA512, [("bsi.sha512_hash", "example-component", "SHA-512 hash")]),
        (
            "bsi/missing_sbom_uri.json",  # It has no component either.
            [
                ("bsi.sbom_uri", "", "an SBOM URI"),
                ("bsi.components", "", "a component to check"),
            ],
        ),
        (SPDX2, [("bsi.sbom_format", "", "a format of SPDX version 3.0.1 or higher")]),
    ],
)
def test_checker_without_rules(path: str, found: list[tuple[str, str, str]]) -> None:
    """BSI reports each requirement that is not met, and has a rule for each."""
    run = _run(_check(path, "bsi"))
    assert run["properties"]["conformant"] is not found
    assert "ruleOutcomes" not in run["properties"]
    assert "taxonomies" not in run
    ids = [rule["id"] for rule in run["tool"]["driver"]["rules"]]
    assert [i for i in ids if i.startswith("bsi.")] == [
        rule_id for rule_id, *_ in found
    ]
    results = [r for r in run["results"] if r["ruleId"].startswith("bsi.")]
    assert len(results) == len(found)
    for result, (_, name, what) in zip(results, found, strict=True):
        text = result["message"]["text"]
        assert text.endswith(f" is missing {what}.")
        assert (f"'{name}'" if name else "The SBOM document") in text


def test_empty_sbom_without_rules(tmp_path: Path) -> None:
    """Each requirement for the document is listed."""
    sbom = tmp_path / "sbom.json"
    context = "https://spdx.org/rdf/3.0.1/spdx-context.jsonld"
    data = json.dumps({"@context": context, "@graph": []})
    sbom.write_text(data, encoding="utf-8")
    run = _run(SbomChecker(str(sbom), compliance="bsi", sbom_spec="spdx3"))
    ids = {r["ruleId"] for r in run["results"] if r["ruleId"].startswith("bsi.")}
    names = ("format", "creator", "timestamp", "uri")
    assert ids == {"bsi.components", *(f"bsi.sbom_{name}" for name in names)}


def test_fingerprint_of_document_problems() -> None:
    """Problems of one element are told apart by message, whatever their order."""
    prints = []
    for texts in (("A.", "B."), ("B.",)):
        checker = _check(SPDX2, "ntia")
        checker.validation_messages.extend(
            ValidationMessage(text, ValidationContext()) for text in texts
        )
        (last,) = (r for r in _run(checker)["results"] if r["message"]["text"] == "B.")
        prints.append(last["partialFingerprints"])
    assert prints[0] == prints[1]


def test_fingerprint_depends_on_the_file(tmp_path: Path) -> None:
    """The same problem in another SBOM is another problem."""
    prints: list[str] = []
    for name in ("a.json", "b.json"):
        shutil.copy(DATA / NO_SUPPLIER2, tmp_path / name)
        run = _run(SbomChecker(str(tmp_path / name), compliance="ntia"))
        prints += [str(result["partialFingerprints"]) for result in run["results"]]
    assert prints and len(set(prints)) == len(prints)


def test_maturity_level_without_rules() -> None:
    """A remark on the chosen level is no problem of the SBOM (§3.20.22)."""
    levels = tuple(SpecMaturity(level=n, id=f"m{n}", title="") for n in (0, 1))
    spec = replace(get_spec("ntia"), maturity_levels=levels)
    checker = RuleBasedChecker(str(DATA / SPDX2), compliance=spec, maturity=1)
    assert len(checker.conformance_messages) == 1
    message = checker.conformance_messages[0]
    run = _run(checker)
    assert not run["results"]
    (remark,) = run["invocations"][0]["toolConfigurationNotifications"]
    assert remark["message"]["text"] == message.validation_message
    descriptor = remark["descriptor"]
    notifications = run["tool"]["driver"]["notifications"]
    assert notifications[descriptor["index"]]["id"] == descriptor["id"]


def test_failure_without_another_error() -> None:
    """An SBOM that fails has an error, whatever the reason."""
    spec = replace(get_spec("ntia"), sbom_specs=("spdx3",))
    run = _run(RuleBasedChecker(str(DATA / SPDX2), compliance=spec))
    errors = [r["ruleId"] for r in run["results"] if r["level"] == "error"]
    assert errors == ["spdx.not-conformant"]


@pytest.mark.parametrize("minified", [False, True])
def test_line_and_fingerprint(tmp_path: Path, minified: bool) -> None:
    """A result has the line of its element; its fingerprint does not change."""
    data = json.loads((DATA / NO_SUPPLIER2).read_text(encoding="utf-8"))
    logs = []
    for change in (False, True):
        if change:  # Solve the first problem; move the others.
            data["packages"][0]["supplier"] = "Organization: X"
            data = {"comment": "x", **data}
        sbom = tmp_path / "sbom.json"
        text = json.dumps(data, indent=None if minified else 2)
        sbom.write_text(text, encoding="utf-8")
        results = _run(SbomChecker(str(sbom), compliance="ntia"))["results"]
        found = {}
        for result in results:
            (place,) = result["locations"]
            (logical,) = place["logicalLocations"]
            region = place["physicalLocation"].get("region")
            assert (region is None) == minified
            if region:
                line = text.splitlines()[region["startLine"] - 1]
                assert json.dumps(logical["name"]) in line
            found[logical["name"]] = result["partialFingerprints"]
        logs.append(found)
    solved = data["packages"][0]["SPDXID"]
    assert solved in logs[0]
    del logs[0][solved]
    assert logs[0] and logs[1] == logs[0]


@pytest.mark.parametrize("standard", ["ntia", "fsct3", "bsi"])
@pytest.mark.parametrize("sbom_spec", ["spdx2", "spdx3"])
def test_unparsable_file(tmp_path: Path, standard: str, sbom_spec: str) -> None:
    """The run failed: there is an error notification, and one result."""
    sbom = tmp_path / "sbom.json"
    sbom.write_text("{", encoding="utf-8")
    run = _run(SbomChecker(str(sbom), compliance=standard, sbom_spec=sbom_spec))
    (invocation,) = run["invocations"]
    assert invocation["executionSuccessful"] is False
    levels = {n["level"] for n in invocation["toolExecutionNotifications"]}
    assert levels == {"error"}
    (result,) = run["results"]
    assert (result["ruleId"], result["level"]) == ("spdx.unreadable-sbom", "error")
    error = invocation["toolExecutionNotifications"][0]["message"]["text"]
    assert result["message"]["text"].endswith(f" {error}")
    assert "could not be read" not in str(invocation)
    outcomes = run["properties"].get("ruleOutcomes", {})
    assert ("missing" in outcomes.values()) == (standard != "bsi")


@pytest.mark.parametrize("file", ["", "no\0file.json"])
def test_no_file(file: str, caplog: pytest.LogCaptureFixture) -> None:
    """Without a file that can be read, the log says so and has no contents."""
    checker = SbomChecker(file, compliance="ntia")
    checker.parsing_errors.clear()
    run = _run(checker, embed_sbom=True)
    assert "could not be read" in str(run["invocations"][0])
    assert ("artifacts" in run) == bool(file)
    assert "contents" not in run.get("artifacts", [{}])[0]
    assert ("not embedded" in caplog.text) == bool(file)


def test_taxon_guids_are_stable() -> None:
    """The GUID of a taxon is the same in every run and version."""
    (taxonomy,) = _run(_check(SPDX2, "ntia"))["taxonomies"]
    assert taxonomy["taxa"][0]["guid"] == "ee45ac73-770a-5ef5-b988-f93e56b59a18"


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("[{0}](x:y)", r"\[{{0}}\](x:y)"),
        (r"[click\](http://evil.example)", r"\[click\\\](http://evil.example)"),
        (r"[click\\](x:y)", r"\[click\\\\\](x:y)"),
        ("[[a]](1)", r"\[\[a\]\](1)"),
        (r"C:\a [b] {c}", r"C:\a [b] {{c}}"),
    ],
)
def test_message_is_literal(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, name: str, expected: str
) -> None:
    """
    Text from the SBOM makes no placeholder (§3.11.5) or link (§3.11.6).

    Escaping link syntax is logged as one warning.
    """
    text = (DATA / NO_SUPPLIER2).read_text(encoding="utf-8")
    sbom = tmp_path / "sbom.json"
    sbom.write_text(text.replace('"glibc"', json.dumps(name)), encoding="utf-8")
    results = _run(SbomChecker(str(sbom), compliance="ntia"))["results"]
    texts = [r["message"]["text"] for r in results]
    assert any(f"'{expected}'" in text for text in texts)
    # The syntax of §3.11.6, up to the link destination.
    link = re.compile(r"\[([^\\\[\]]|\\[\\\[\]])*\]\(")
    assert not any(link.search(text) for text in texts)
    assert caplog.text.count("have link syntax") == ("](" in name)


def _location(run: dict[str, Any]) -> tuple[str, str]:
    """Get (uri, base id) of the SBOM file, after a check that all agree."""
    location = run["artifacts"][0]["location"]
    for result in run["results"]:
        (place,) = result["locations"]
        assert place["physicalLocation"]["artifactLocation"] == {
            **location,
            "index": 0,
        }
    ((base_id, base),) = run["originalUriBaseIds"].items()
    assert base.keys() == {"description"}  # No absolute "uri".
    assert location.keys() == {"uri", "uriBaseId"}
    assert location["uriBaseId"] == base_id
    return location["uri"], base_id


@pytest.mark.parametrize("path", [NO_SUPPLIER2, RDF])
def test_location_does_not_depend_on_path_form(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    path: str,
) -> None:
    """Every way to give the same file gives the same log."""
    folder = tmp_path / "sboms"
    folder.mkdir()
    name = "app" + "".join(Path(path).suffixes[-2:])
    shutil.copy(DATA / path, folder / name)
    (tmp_path / "x").mkdir()
    (tmp_path / "x" / f"link.{name}").symlink_to(folder / name)
    (tmp_path / "folder-link").symlink_to(folder)
    monkeypatch.chdir(tmp_path)
    logs = set()
    for given in (
        str(folder / name),
        str(tmp_path / "x" / ".." / "sboms" / name),
        f"sboms/{name}",
        f"./sboms/{name}",
        f"sboms/../sboms/{name}",
        f"../{tmp_path.name}/sboms/{name}",
        f"folder-link/{name}",
        f"x/link.{name}",
    ):
        run = _run(SbomChecker(given, compliance="ntia"))
        assert run["results"]
        assert _location(run) == (f"sboms/{name}", "%SRCROOT%")
        logs.add(json.dumps(run))
    assert len(logs) == 1

    monkeypatch.chdir(folder)
    logs = {
        json.dumps(_run(SbomChecker(given, compliance="ntia")))
        for given in (name, f"./{name}", str(folder / name))
    }
    assert len(logs) == 1
    assert _location(json.loads(logs.pop())) == (name, "%SRCROOT%")
    assert "outside the working directory" not in caplog.text


@pytest.mark.parametrize(
    ("name", "uri"),
    [
        ("a b.json", "a%20b.json"),
        ("sbóm.json", "sb%C3%B3m.json"),
        pytest.param("a:b.json", "a%3Ab.json", marks=POSIX_ONLY),
        ("A#b.json", "A%23b.json"),
        ("a%20b.json", "a%2520b.json"),
        ("..a.json", "..a.json"),
    ],
)
def test_encoded_location(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str, uri: str
) -> None:
    """The path is percent-encoded (§3.10.1), so no name looks like a scheme."""
    monkeypatch.chdir(tmp_path)
    for path, expected in ((name, uri), (f"{name}/{name}", f"{uri}/{uri}")):
        # The file need not exist to be located.
        run = _run(SbomChecker(path, compliance="ntia"))
        assert _location(run) == (expected, "%SRCROOT%")
        assert unquote(expected) == path


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        ("{top}/out/a b.json", ("a%20b.json", "SBOMDIR")),
        ("../out/a b.json", ("a%20b.json", "SBOMDIR")),
        # Without "link/..", this is another file (§3.10.2 NOTE 1).
        pytest.param("link/../a b.json", ("a%20b.json", "SBOMDIR"), marks=POSIX_ONLY),
        # Through a link to outside, the path of the link is under it.
        ("{top}/cwd/link/a b.json", ("link/a%20b.json", "%SRCROOT%")),
        ("./link/a b.json", ("link/a%20b.json", "%SRCROOT%")),
        ("{top}/cwd-link/link/a b.json", ("link/a%20b.json", "%SRCROOT%")),
    ],
)
def test_location_outside_working_directory(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    given: str,
    expected: tuple[str, str],
) -> None:
    """A file outside is located by name, with one warning, and never by ``..``."""
    for folder in ("cwd", "out/deep"):
        (tmp_path / folder).mkdir(parents=True)
    for folder in ("out", "out/deep"):
        shutil.copy(DATA / NO_SUPPLIER2, tmp_path / folder / "a b.json")
    link_target = "out/deep" if given.startswith("link/..") else "out"
    (tmp_path / "cwd" / "link").symlink_to(tmp_path / link_target)
    (tmp_path / "cwd-link").symlink_to(tmp_path / "cwd")
    monkeypatch.chdir(tmp_path / "cwd")
    run = _run(SbomChecker(given.format(top=tmp_path), compliance="ntia"))
    assert run["results"]
    assert _location(run) == expected
    warned = caplog.text.count("outside the working directory")
    assert warned == (expected[1] == "SBOMDIR")
    assert json.dumps(str(tmp_path))[1:-1] not in json.dumps(run)


def test_location_on_another_drive(monkeypatch: pytest.MonkeyPatch) -> None:
    """A file that has no relative path is located by name."""

    def fail(*_: str) -> str:
        raise ValueError("path is on mount 'D:', start on mount 'C:'")

    monkeypatch.setattr(os.path, "relpath", fail)
    assert _location(_run(_check(SPDX2, "ntia"))) == (Path(SPDX2).name, "SBOMDIR")


@pytest.mark.parametrize("cwd", ["top", "other"])
@pytest.mark.parametrize(
    "folder_name", ["it's a#b", pytest.param("it's \\ b", marks=POSIX_ONLY)]
)
@pytest.mark.parametrize("suffix", ["txt", "yaml", "rdf"])
def test_no_absolute_path_in_messages(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    cwd: str,
    folder_name: str,
    suffix: str,
) -> None:
    """An error names the file as its location does, however it is given."""
    folder = tmp_path / "top" / folder_name
    folder.mkdir(parents=True)
    (tmp_path / "other").mkdir()
    sbom = folder / f"a.{suffix}"
    sbom.write_text("{", encoding="utf-8")
    link = tmp_path / "top" / "link"
    link.symlink_to(folder)
    monkeypatch.chdir(tmp_path / cwd)
    for given in (sbom, link / sbom.name):
        checker = SbomChecker(str(given), compliance="ntia")
        assert str(given) in checker.parsing_errors[0]
        checker.parsing_errors.append(f"No {str(given)!r} or {sbom.resolve()}.")
        checker.parsing_errors.append(checker.parsing_errors[-1])
        run = _run(checker)
        path = unquote(_location(run)[0])
        assert path == (f"{folder_name}/{sbom.name}" if cwd == "top" else sbom.name)
        notifications = run["invocations"][0]["toolExecutionNotifications"]
        texts = [entry["message"]["text"] for entry in notifications]
        assert len(texts) == 2
        assert path in texts[0]
        quote = repr(str(given))[0]
        assert texts[1] == f"No {quote}{path}{quote} or {path}."
        assert json.dumps(str(tmp_path))[1:-1] not in json.dumps(run)


def test_other_paths_in_messages_are_kept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Only an absolute path of the SBOM that stands alone is replaced."""
    monkeypatch.chdir(tmp_path)
    sbom = tmp_path / "sbom.json"
    shutil.copy(DATA / SPDX2, sbom)
    checker = SbomChecker(str(sbom), compliance="ntia")
    text = f"See http://x.org{sbom}, {sbom}/part, ./sbom.json and /o/sbom.json."
    checker.conformance_messages.append(ValidationMessage(text, ValidationContext()))
    checker.validation_messages.append(
        ValidationMessage(f"Wrong namespace: {sbom}", ValidationContext())
    )
    texts = {r["message"]["text"] for r in _run(checker)["results"]}
    assert {text, "Wrong namespace: sbom.json"} <= texts


@POSIX_ONLY
def test_no_working_directory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Without a working directory the SBOM is located by its file name."""
    checker = SbomChecker(str(DATA / SPDX2), compliance="ntia")
    gone = tmp_path / "gone"
    gone.mkdir()
    monkeypatch.chdir(gone)
    gone.rmdir()
    checker.file = "sub/sbom.json"
    location = _run(checker)["artifacts"][0]["location"]
    assert location == {"uri": "sbom.json", "uriBaseId": "SBOMDIR"}


@pytest.mark.parametrize(
    ("path", "standard", "text", "level"),
    [
        (SPDX2, "bsi", "", "warning"),
        (NO_SUPPLIER2, "ntia", "Remark.", "warning"),
        (NO_SUPPLIER2, "ntia", "Advisory: remark.", "note"),
        (SPDX2, "ntia", "Remark.", "warning"),
        (SPDX2, "ntia", "Advisory: remark.", "note"),
    ],
)
def test_conformance_message_level(
    path: str, standard: str, text: str, level: str
) -> None:
    """The level depends on the message, not on the verdict (§3.27.10)."""
    checker = _check(path, standard)
    if text:
        message = ValidationMessage(text, ValidationContext())
        checker.conformance_messages.append(message)
    (result,) = (
        r for r in _run(checker)["results"] if r["ruleId"] == "spdx.conformance-message"
    )
    assert result["level"] == level


@pytest.mark.parametrize("path", [SPDX2, SPDX3])
@pytest.mark.parametrize("standard", ["ntia", "fsct3", "bsi"])
def test_skipped_validation(path: str, standard: str) -> None:
    """The run disables the validation rule only if it is skipped (§3.20.5)."""
    sbom_spec = "spdx3" if path == SPDX3 else "spdx2"
    for validate in (True, False):
        checker = SbomChecker(
            str(DATA / path), validate, compliance=standard, sbom_spec=sbom_spec
        )
        run = _run(checker)
        overrides = run["invocations"][0].get("ruleConfigurationOverrides", [])
        assert len(overrides) == (0 if validate else 1)
        for override in overrides:
            assert override["configuration"] == {"enabled": False}
            rule = run["tool"]["driver"]["rules"][override["descriptor"]["index"]]
            assert rule["id"] == "spdx.validation-message"
            assert override["descriptor"]["id"] == rule["id"]


@pytest.mark.parametrize("standard", ["ntia", "bsi"])
@pytest.mark.parametrize("data", [b'{"a": "\r\n"}', b"\xff\x00"])
def test_embedded_sbom(tmp_path: Path, data: bytes, standard: str) -> None:
    """The file is embedded on request, as text or, if not UTF-8, as binary."""
    sbom = tmp_path / "sbom.json"
    sbom.write_bytes(data)
    checker = SbomChecker(str(sbom), compliance=standard)
    assert "contents" not in _run(checker)["artifacts"][0]
    contents = _run(checker, embed_sbom=True)["artifacts"][0]["contents"]
    if data.startswith(b"{"):
        assert contents == {"text": data.decode()}
    else:
        assert contents == {"binary": "/wA="}


@pytest.mark.parametrize("path", [SPDX2, NO_SUPPLIER2])
@pytest.mark.parametrize("output", ["sarif", "sarif-sbom"])
def test_cli(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], path: str, output: str
) -> None:
    """The log is the same on stdout, in a file, and in a second run."""
    out_file = tmp_path / "out.sarif"
    command = ["sbomcheck", str(DATA / path), "-r", output]
    for argv in (command, [*command, "-o", str(out_file)]):
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(sys, "argv", argv)
            with pytest.raises(SystemExit) as exc:
                main.main()
        assert exc.value.code == (0 if path == SPDX2 else 1)
    log = capsys.readouterr().out
    assert log == out_file.read_text(encoding="utf-8")
    assert log.isascii()  # So that any console can show it.
    assert next(iter(json.loads(log))) == "version"  # §3.13.2
    run = json.loads(log)["runs"][0]
    assert ("contents" in run["artifacts"][0]) == (output == "sarif-sbom")


def test_write_failure(tmp_path: Path) -> None:
    """A report file that cannot be written gives False."""
    assert not print_output(
        _check(SPDX2, "ntia"),
        output_type="sarif",
        output_file=str(tmp_path),
        verbose=False,
    )
