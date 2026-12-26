# SPDX-FileCopyrightText: 2026 SPDX contributors
# SPDX-FileType: SOURCE
# SPDX-License-Identifier: Apache-2.0

"""SARIF 2.1.0 report generation.

Emits a SARIF log (SARIF 2.1.0 §3.13 "sarifLog object") with one run
(SARIF 2.1.0 §3.14 "run object") so conformance results can be consumed
by code-scanning and other static-analysis tooling, as requested in
issue #389.

For standards with a declarative rule catalogue (``ntia``, ``fsct3``)
the driver advertises every emitted rule as a reportingDescriptor
(SARIF 2.1.0 §3.49 "reportingDescriptor object"), the spec categories
and clauses as taxonomies (SARIF 2.1.0 §3.14.8 "taxonomies property"),
and one result (SARIF 2.1.0 §3.27 "result object") per finding from
each active rule's probe. Standards without a catalogue yet (``bsi``)
still produce a valid log: validation, conformance, parsing and graph
messages are reported under generic rules.
"""

from __future__ import annotations

import uuid
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as _package_version
from pathlib import Path
from typing import TYPE_CHECKING, Any

from . import probes
from .registry import get_spec, spec_ids

if TYPE_CHECKING:
    from .base_checker import BaseChecker
    from .model import Finding
    from .spec import Spec, SpecRule

# SARIF 2.1.0 §3.13.3 "$schema property": the schema URI published with
# the errata-01 text this emitter follows.
_SCHEMA_URI = (
    "https://docs.oasis-open.org/sarif/sarif/v2.1.0/errata01/os/"
    "schemas/sarif-schema-2.1.0.json"
)
_INFORMATION_URI = "https://github.com/spdx/ntia-conformance-checker"

# Compliance-standard ids that map onto a declarative spec catalogue.
# ``fsct3-min`` is the minimum-expectation assessment of the ``fsct3``
# catalogue; ``bsi`` has no catalogue yet and uses generic rules only.
_SPEC_ID_BY_STANDARD = {"ntia": "ntia", "fsct3-min": "fsct3", "fsct3": "fsct3"}

# Generic rules for messages that do not come from a spec rule probe.
# Each entry: rule id -> (name, short description, default level).
_GENERIC_RULES: dict[str, tuple[str, str, str]] = {
    "SBOM-PARSING-ERROR": (
        "SbomParsingError",
        "The SBOM document could not be parsed.",
        "error",
    ),
    "SBOM-VALIDATION": (
        "SbomValidation",
        "The SBOM document is not valid against its specification.",
        "error",
    ),
    "SBOM-CONFORMANCE": (
        "SbomConformance",
        "A conformance issue was found in the SBOM document.",
        "error",
    ),
    "SBOM-GRAPH-UNKNOWN-POINTER": (
        "SbomGraphUnknownPointer",
        "A relationship points to a missing element.",
        "error",
    ),
    "SBOM-GRAPH-FLOATING-COMPONENT": (
        "SbomGraphFloatingComponent",
        "A component is disconnected from the primary software tree.",
        "warning",
    ),
}


def _tool_version() -> str:
    """Return the installed package version, or ``unknown``."""
    try:
        return _package_version("ntia-conformance-checker")
    except PackageNotFoundError:
        return "unknown"


def _guid(*parts: str) -> str:
    """Deterministic GUID for a taxonomy or taxon (SARIF 2.1.0 §3.19.6)."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "/".join(parts)))


def _artifact_uri(checker: BaseChecker) -> str:
    """URI of the analyzed SBOM, as given on the command line.

    Only the file name is emitted when the path is absolute, so reports
    do not leak local directory names (SARIF 2.1.0 §3.4 "artifactLocation
    object").
    """
    file = getattr(checker, "file", "") or ""
    if not file:
        return "sbom"
    path = Path(file)
    return path.name if path.is_absolute() else file


def _location(checker: BaseChecker, finding: Finding | None = None) -> dict[str, Any]:
    """Build a result location (SARIF 2.1.0 §3.28 "location object")."""
    location: dict[str, Any] = {
        "physicalLocation": {
            "artifactLocation": {"uri": _artifact_uri(checker)},
        }
    }
    if finding is not None and not finding.is_document_level:
        logical: dict[str, Any] = {
            "fullyQualifiedName": finding.component_id,
            "kind": "component",
        }
        if finding.component_name:
            logical["name"] = finding.component_name
        location["logicalLocations"] = [logical]
    return location


def _relationship(taxonomy_name: str, taxon_id: str, kind: str) -> dict[str, Any]:
    """Rule-to-taxon relationship (SARIF 2.1.0 §3.53
    "reportingDescriptorRelationship object")."""
    return {
        "target": {
            "id": taxon_id,
            "guid": _guid(_INFORMATION_URI, taxonomy_name, taxon_id),
            "toolComponent": {
                "name": taxonomy_name,
                "guid": _guid(_INFORMATION_URI, taxonomy_name),
            },
        },
        "kinds": [kind],
    }


def _rule_descriptor(spec: Spec, rule: SpecRule) -> dict[str, Any]:
    """Catalogue entry for one spec rule (SARIF 2.1.0 §3.49)."""
    warning = rule.warning or f"{rule.element_description.capitalize()} is missing."
    descriptor: dict[str, Any] = {
        "id": spec.rule_id(rule),
        "name": spec.report_name(rule),
        "shortDescription": {"text": warning},
        "fullDescription": {"text": rule.competency_question or warning},
        "defaultConfiguration": {"level": spec.severity(rule)},
        "properties": {
            "slug": rule.slug,
            "elementId": rule.element_id,
            "status": rule.status,
            "provision": rule.provision,
            "maturity": spec.maturity_id(rule),
            "tags": ["sbom", "conformance", spec.id],
        },
    }
    help_uri = spec.rule_uri(rule)
    if help_uri:
        descriptor["helpUri"] = help_uri
    relationships: list[dict[str, Any]] = []
    if spec.taxonomies.category:
        relationships.append(
            _relationship(spec.taxonomies.category, rule.spec_category, "superset")
        )
    if spec.taxonomies.clause and rule.spec_clause_number:
        relationships.append(
            _relationship(spec.taxonomies.clause, rule.spec_clause_number, "equal")
        )
    if relationships:
        descriptor["relationships"] = relationships
    return descriptor


def _generic_descriptor(rule_id: str) -> dict[str, Any]:
    """Catalogue entry for a generic (non-spec) rule."""
    name, description, level = _GENERIC_RULES[rule_id]
    return {
        "id": rule_id,
        "name": name,
        "shortDescription": {"text": description},
        "defaultConfiguration": {"level": level},
        "properties": {"tags": ["sbom", "conformance"]},
    }


def _taxonomies(spec: Spec) -> list[dict[str, Any]]:
    """Category and clause taxonomies (SARIF 2.1.0 §3.14.8).

    Each category becomes a taxon in the category taxonomy and each
    distinct clause number a taxon in the clause taxonomy, matching the
    relationships emitted on the rule descriptors.
    """
    taxonomies: list[dict[str, Any]] = []
    if spec.taxonomies.category:
        taxa: list[dict[str, Any]] = []
        for category in spec.categories:
            taxon: dict[str, Any] = {
                "id": category.id,
                "guid": _guid(_INFORMATION_URI, spec.taxonomies.category, category.id),
                "name": category.title.replace(" ", ""),
                "shortDescription": {"text": category.title},
            }
            if category.description:
                taxon["fullDescription"] = {"text": category.description}
            taxa.append(taxon)
        taxonomies.append(
            {
                "name": spec.taxonomies.category,
                "guid": _guid(_INFORMATION_URI, spec.taxonomies.category),
                "informationUri": spec.uri or _INFORMATION_URI,
                "shortDescription": {"text": spec.title},
                "taxa": taxa,
            }
        )
    if spec.taxonomies.clause:
        clause_taxa: dict[str, dict[str, Any]] = {}
        for rule in spec.emitted_rules():
            if not rule.spec_clause_number:
                continue
            clause_taxa.setdefault(
                rule.spec_clause_number,
                {
                    "id": rule.spec_clause_number,
                    "guid": _guid(
                        _INFORMATION_URI,
                        spec.taxonomies.clause,
                        rule.spec_clause_number,
                    ),
                    "shortDescription": {
                        "text": rule.spec_clause_name or rule.spec_clause_number
                    },
                },
            )
        taxonomies.append(
            {
                "name": spec.taxonomies.clause,
                "guid": _guid(_INFORMATION_URI, spec.taxonomies.clause),
                "informationUri": spec.uri or _INFORMATION_URI,
                "shortDescription": {"text": f"Clauses of {spec.title}"},
                "taxa": [clause_taxa[key] for key in sorted(clause_taxa)],
            }
        )
    return taxonomies


def _finding_result(
    checker: BaseChecker, spec: Spec, rule: SpecRule, finding: Finding
) -> dict[str, Any]:
    """One SARIF result for a probe finding (SARIF 2.1.0 §3.27)."""
    warning = rule.warning or f"{rule.element_description.capitalize()} is missing."
    if finding.note:
        message = finding.note
    elif finding.is_document_level:
        message = warning
    elif finding.component_name:
        message = f"{warning} Component: {finding.component_name}."
    else:
        message = f"{warning} Component: {finding.component_id}."
    return {
        "ruleId": spec.rule_id(rule),
        "level": spec.severity(rule),
        "kind": "fail",
        "message": {"text": message},
        "locations": [_location(checker, finding)],
        "properties": {
            "elementId": rule.element_id,
            "componentId": finding.component_id,
            "componentName": finding.component_name,
        },
    }


def _generic_result(checker: BaseChecker, rule_id: str, message: str) -> dict[str, Any]:
    """One SARIF result under a generic rule (SARIF 2.1.0 §3.27)."""
    return {
        "ruleId": rule_id,
        "level": _GENERIC_RULES[rule_id][2],
        "kind": "fail",
        "message": {"text": message},
        "locations": [_location(checker)],
    }


def _generic_results(checker: BaseChecker) -> list[dict[str, Any]]:
    """Results for parsing/validation/conformance/graph messages."""
    results: list[dict[str, Any]] = []
    for error in getattr(checker, "parsing_errors", []) or []:
        results.append(_generic_result(checker, "SBOM-PARSING-ERROR", str(error)))
    for msg in getattr(checker, "validation_messages", []) or []:
        text = getattr(msg, "validation_message", "")
        if text:
            results.append(_generic_result(checker, "SBOM-VALIDATION", str(text)))
    for msg in getattr(checker, "conformance_messages", []) or []:
        text = getattr(msg, "validation_message", "")
        if text:
            results.append(_generic_result(checker, "SBOM-CONFORMANCE", str(text)))
    missing_ids: set[str] = getattr(checker, "missing_element_ids", set()) or set()
    edges: dict[str, list[str]] = getattr(checker, "unknown_pointer_edges", {}) or {}
    for source in sorted(edges):
        for target in sorted(edges[source]):
            if target in missing_ids or source in missing_ids:
                results.append(
                    _generic_result(
                        checker,
                        "SBOM-GRAPH-UNKNOWN-POINTER",
                        f"Element '{source}' links to missing element '{target}'.",
                    )
                )
    for component_id in sorted(
        getattr(checker, "floating_component_ids", set()) or set()
    ):
        results.append(
            _generic_result(
                checker,
                "SBOM-GRAPH-FLOATING-COMPONENT",
                f"Component '{component_id}' is disconnected from the "
                "primary software tree and was ignored during compliance.",
            )
        )
    return results


def _spec_for(checker: BaseChecker) -> Spec | None:
    """Return the rule catalogue for the checker's standard, if any."""
    standard = getattr(checker, "compliance_standard", "") or ""
    spec_id = _SPEC_ID_BY_STANDARD.get(standard, standard)
    if spec_id in spec_ids():
        return get_spec(spec_id)
    return None


def _spec_results(checker: BaseChecker, spec: Spec) -> list[dict[str, Any]]:
    """One result per finding from each active rule's probe."""
    results: list[dict[str, Any]] = []
    for rule in spec.active_rules():
        if rule.probe is None:
            continue
        probe_fn = probes.lookup(rule.probe.name)
        for finding in probe_fn(checker, **rule.probe.params):
            results.append(_finding_result(checker, spec, rule, finding))
    return results


def _table_results(checker: BaseChecker) -> list[dict[str, Any]]:
    """Failed-requirement results for standards without a catalogue.

    No rule catalogue exists for such a standard yet (e.g. bsi), so each
    failed requirement from the checker's table is reported under the
    generic conformance rule; the log is never silently empty for a
    non-conformant SBOM.
    """
    return [
        _generic_result(checker, "SBOM-CONFORMANCE", f"Requirement not met: {label}")
        for label, provided in getattr(checker, "table_elements", []) or []
        if not provided
    ]


def report_sarif(checker: BaseChecker) -> dict[str, Any]:
    """Build a SARIF 2.1.0 log dict for a checker's results.

    Args:
        checker: The checker with results to report.

    Returns:
        dict[str, Any]: The SARIF log, with JSON types only. Results are
            sorted by rule id and message so the same SBOM always gives
            the same output.
    """
    spec = _spec_for(checker)
    parsing_errors = getattr(checker, "parsing_errors", []) or []

    rules: list[dict[str, Any]] = []
    results: list[dict[str, Any]] = []
    taxonomies: list[dict[str, Any]] = []

    if spec is not None:
        rules.extend(_rule_descriptor(spec, rule) for rule in spec.emitted_rules())
        taxonomies = _taxonomies(spec)
        if not parsing_errors:
            results.extend(_spec_results(checker, spec))

    generic = _generic_results(checker)
    if spec is None and not parsing_errors:
        generic.extend(_table_results(checker))
    if generic:
        used = {str(result["ruleId"]) for result in generic}
        rules.extend(
            _generic_descriptor(rule_id)
            for rule_id in sorted(used)
            if rule_id in _GENERIC_RULES
        )
        results.extend(generic)

    results.sort(key=lambda r: (str(r["ruleId"]), str(r["message"]["text"])))

    run: dict[str, Any] = {
        "tool": {
            "driver": {
                "name": "sbomcheck",
                "fullName": "ntia-conformance-checker",
                "informationUri": _INFORMATION_URI,
                "version": _tool_version(),
                "rules": rules,
            }
        },
        "invocations": [{"executionSuccessful": not parsing_errors}],
        "results": results,
        "properties": {
            "complianceStandard": getattr(checker, "compliance_standard", ""),
            "sbomSpec": getattr(checker, "sbom_spec", ""),
            "isConformant": bool(getattr(checker, "compliant", False)),
        },
    }
    if taxonomies:
        run["taxonomies"] = taxonomies

    # SARIF 2.1.0 §3.13.2 "version property" shall be "2.1.0".
    return {"version": "2.1.0", "$schema": _SCHEMA_URI, "runs": [run]}
