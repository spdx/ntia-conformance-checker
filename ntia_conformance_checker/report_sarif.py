# SPDX-FileContributor: Arthit Suriyawongkul
# SPDX-FileCopyrightText: 2026-present SPDX contributors
# SPDX-FileType: SOURCE
# SPDX-License-Identifier: Apache-2.0

"""
SARIF report.

Clause numbers are those of SARIF 2.1.0 incorporating Errata 01:
https://docs.oasis-open.org/sarif/sarif/v2.1.0/errata01/os/sarif-v2.1.0-errata01-os-complete.html

Every checker reports the tool and the verdict. A checker that evaluates a
:class:`~.spec.Spec` also reports its rules, their categories and
their outcomes.

* If the SBOM cannot be parsed, the run failed: each error is a notification
  (§3.58.6 "level property"). There is no result. A checker with rules gives
  the outcome ``missing`` for each rule that it would check.
"""

from __future__ import annotations

import re
import uuid
from importlib.metadata import PackageNotFoundError, version
from typing import TYPE_CHECKING, Any

from .constants import MATURITY_ADVISORY

if TYPE_CHECKING:
    from collections.abc import Mapping

    from .base_checker import BaseChecker
    from .model import RuleResult
    from .spec import Spec, SpecRule

_SARIF_VERSION = "2.1.0"
_SARIF_SCHEMA = "https://json.schemastore.org/sarif-2.1.0.json"
_TOOL_NAME = "ntia-conformance-checker"
_TOOL_URI = "https://github.com/spdx/ntia-conformance-checker"

# Notifications, in the order that the driver describes them.
_PARSING_ERROR = "spdx.parsing-error"
_MATURITY_LEVEL = "sbomcheck.maturity-level"


def _message(text: str) -> dict[str, str]:
    """
    Build a message object from literal text.

    Args:
        text: The text to show, which may come from the SBOM.

    Returns:
        dict[str, str]: The message, with braces doubled so that they are not
            placeholders (§3.11.5).
    """
    return {"text": text.replace("{", "{{").replace("}", "}}")}


# ---- Rules and taxonomy ---------------------------------------------------


def _guid(name: str) -> str:
    """
    Derive a GUID-valued string (§3.5.3) from a name.

    Args:
        name: A name that is unique among the names used in the log.

    Returns:
        str: The GUID, always the same for the same name.
    """
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"{_TOOL_URI}#{name}"))


def _taxonomy_ref(spec: Spec) -> dict[str, str]:
    """
    Refer to the category taxonomy of a standard.

    Args:
        spec: A standard that names its category taxonomy.

    Returns:
        dict[str, str]: The name, and the GUID that the lookup needs (§3.54.2
            "toolComponent lookup"); derived from the name, so it is stable.
    """
    name = spec.taxonomies.category
    return {"name": name, "guid": _guid(name)}


def _taxon_ref(spec: Spec, category_id: str) -> dict[str, str]:
    """
    Refer to a category within the taxonomy of a standard.

    Args:
        spec: A standard that names its category taxonomy.
        category_id: The id of the category.

    Returns:
        dict[str, str]: The id, and the GUID that a reference needs (§3.52.2
            "Constraints"); derived from the names, so it is stable.
    """
    guid = _guid(f"{spec.taxonomies.category}/{category_id}")
    return {"id": category_id, "guid": guid}


def _taxonomy(spec: Spec) -> dict[str, Any]:
    """
    Describe the categories of a standard (§3.19.3 "Taxonomies").

    Args:
        spec: A standard that names its category taxonomy.

    Returns:
        dict[str, Any]: An element of ``run.taxonomies``, with a taxon for
            each category.
    """
    return {
        **_taxonomy_ref(spec),
        **({"informationUri": spec.uri} if spec.uri else {}),
        "shortDescription": _message(f"Categories of {spec.title}."),
        "taxa": [
            {
                **_taxon_ref(spec, category.id),
                "name": category.title,
                "shortDescription": _message(
                    category.description or f"{category.title} of {spec.title}."
                ),
            }
            for category in spec.categories
        ],
    }


def _descriptor(spec: Spec, rule: SpecRule, checked: bool) -> dict[str, Any]:
    """
    Describe a rule of a standard (§3.49 "reportingDescriptor object").

    Args:
        spec: The standard.
        rule: A rule of the standard.
        checked: Whether the checker evaluated the rule.

    Returns:
        dict[str, Any]: The rule metadata. Its default configuration (§3.50.1)
            enables a rule that is checked at the baseline maturity level.
    """
    short = rule.warning or f"{rule.element_description or rule.slug} is missing."
    clause = " ".join(filter(None, (rule.spec_clause_number, rule.spec_clause_name)))
    source = f"{spec.title}, {clause}" if clause else spec.title
    full = f"{short} This is a {rule.provision} of {spec.title}."
    if not checked:
        full += " The checker lists this rule but did not check it."
    elif rule.check_limitation:
        full += f" {rule.check_limitation}"
    properties = {
        "tags": ["sbom", spec.id],  # §3.8.2 "Tags"
        "elementId": rule.element_id,
        "elementConceptUris": list(rule.element_concept_uris),
        "specClauseNumber": rule.spec_clause_number,
        "specClauseName": rule.spec_clause_name,
        "provision": rule.provision,
        "maturityLevel": rule.maturity,
        "maturity": spec.maturity_id(rule),
        "status": rule.status,
    }
    uri = spec.rule_uri(rule)
    help_text = _message(f"See {source}.")
    if uri:  # §3.12.4 "markdown property"
        link_text = re.sub(r"([\\\[\]*_`<])", r"\\\1", source)
        link_text = link_text.replace("{", "{{").replace("}", "}}")
        help_text["markdown"] = f"See [{link_text}](<{uri}>)."
    enabled = checked and rule.maturity == 0
    relationships = []
    if spec.taxonomies.category:  # §3.53.3 "kinds property"
        taxon = _taxon_ref(spec, rule.spec_category)
        target = {**taxon, "toolComponent": _taxonomy_ref(spec)}
        relationships.append({"target": target, "kinds": ["superset"]})
    return {
        "id": spec.rule_id(rule),
        "name": spec.report_name(rule),
        "shortDescription": _message(short),
        "fullDescription": _message(full),
        "help": help_text,
        **({"helpUri": uri} if uri else {}),
        "defaultConfiguration": {"enabled": enabled, "level": spec.severity(rule)},
        "relationships": relationships,
        "properties": properties,
    }


# ---- Log ------------------------------------------------------------------


def _driver() -> dict[str, Any]:
    """
    Describe the tool (§3.19 "toolComponent object").

    Returns:
        dict[str, Any]: The driver, without rules.
    """
    try:
        tool_version = version(_TOOL_NAME)
    except PackageNotFoundError:
        tool_version = "0.0.0"
    return {
        "name": _TOOL_NAME,
        "version": tool_version,
        "informationUri": _TOOL_URI,
        "notifications": [
            {
                "id": _PARSING_ERROR,
                "shortDescription": _message("The SBOM could not be parsed."),
            },
            {
                "id": _MATURITY_LEVEL,
                "shortDescription": _message("The maturity level adds no rule."),
            },
        ],
        "rules": [],
    }


def _invocation(checker: BaseChecker) -> dict[str, Any]:
    """
    Describe the run of the tool (§3.20 "invocation object").

    Args:
        checker: The checker.

    Returns:
        dict[str, Any]: The invocation. It is not successful if the SBOM was
            not parsed, and then has a notification for each distinct error.
            A remark on the chosen maturity level is about the tool, not the
            SBOM (§3.20.22 "toolConfigurationNotifications property").
    """
    errors: list[str] = []
    if not checker.doc:
        errors = checker.parsing_errors or ["The SBOM could not be read."]
    invocation: dict[str, Any] = {
        "executionSuccessful": bool(checker.doc),
        "toolExecutionNotifications": [
            {
                "descriptor": {"id": _PARSING_ERROR, "index": 0},
                "level": "error",
                "message": _message(error),
            }
            for error in dict.fromkeys(errors)
        ],
    }
    remarks = [
        message.validation_message
        for message in checker.conformance_messages
        if message.validation_message.startswith(MATURITY_ADVISORY)
    ]
    if remarks:
        invocation["toolConfigurationNotifications"] = [
            {
                "descriptor": {"id": _MATURITY_LEVEL, "index": 1},
                "level": "note",
                "message": _message(remark),
            }
            for remark in remarks
        ]
    return invocation


def _add_rules(
    run: dict[str, Any],
    spec: Spec,
    outcomes: Mapping[str, RuleResult],
) -> None:
    """
    Add the rules of a standard, and their categories, to a run.

    A rule that the maturity level of the run turns on is off by default, so the
    invocation overrides its configuration (§3.20.5
    "ruleConfigurationOverrides property").

    Args:
        run: The run to add to.
        spec: The standard that the checker evaluates.
        outcomes: Rule id to its result, for every rule of ``spec``.
    """
    driver = run["tool"]["driver"]
    overrides = []
    for rule in spec.emitted_rules():
        result = outcomes[spec.rule_id(rule)]
        checked = result.outcome in ("present", "missing")
        if checked and rule.maturity > 0:
            reference = {"id": result.rule_id, "index": len(driver["rules"])}
            overrides.append(
                {"descriptor": reference, "configuration": {"enabled": True}}
            )
        driver["rules"].append(_descriptor(spec, rule, checked))
    if overrides:
        invocation = run["invocations"][0]
        invocation["ruleConfigurationOverrides"] = overrides
    if spec.taxonomies.category:  # §3.14.8 "taxonomies property"
        run["taxonomies"] = [_taxonomy(spec)]
        driver["supportedTaxonomies"] = [_taxonomy_ref(spec)]


def report_sarif(
    checker: BaseChecker,
    spec: Spec | None = None,
    rule_results: Mapping[str, RuleResult] | None = None,
) -> dict[str, Any]:
    """
    Build a SARIF 2.1.0 log (§3.13 "sarifLog object").

    Args:
        checker: The checker with results to report.
        spec: The standard that the checker evaluates, if it is rule-based.
        rule_results: Rule id to its result, for every rule of ``spec``.

    Returns:
        dict[str, Any]: The log, with JSON types only.
    """
    outcomes = rule_results or {}
    driver = _driver()
    properties: dict[str, Any] = {
        "conformant": checker.compliant,
        "complianceStandard": checker.compliance_standard,
        "sbomSpec": checker.sbom_spec,
        "sbomName": checker.sbom_name or "",
        "componentsEvaluated": checker.components_evaluated,
    }
    run: dict[str, Any] = {
        "tool": {"driver": driver},
        "invocations": [_invocation(checker)],
        "columnKind": "unicodeCodePoints",
        "results": [],
        "properties": properties,
    }
    if spec is not None:
        properties["maturityTarget"] = checker.maturity
        properties["ruleOutcomes"] = {k: v.outcome for k, v in outcomes.items()}
        _add_rules(run, spec, outcomes)
    return {"version": _SARIF_VERSION, "$schema": _SARIF_SCHEMA, "runs": [run]}
