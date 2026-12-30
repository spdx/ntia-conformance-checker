# SPDX-FileContributor: Arthit Suriyawongkul
# SPDX-FileCopyrightText: 2026-present SPDX contributors
# SPDX-FileType: SOURCE
# SPDX-License-Identifier: Apache-2.0

"""
SARIF report.

Clause numbers are those of SARIF 2.1.0 incorporating Errata 01:
https://docs.oasis-open.org/sarif/sarif/v2.1.0/errata01/os/sarif-v2.1.0-errata01-os-complete.html

Every checker reports the tool, the SBOM file, problems in the SBOM document,
and the verdict. A checker that evaluates a :class:`~.spec.Spec` also reports
its rules and their categories. Any other checker gives the requirements that
are not met.

Results are problems only. Tools that import a log, such as GitHub code scanning
and GitLab, do not read ``kind``, so they would show a rule that passed as a
problem. ``run.properties`` has the outcome of every rule.

* If the SBOM cannot be parsed, the run failed: each error is a notification
  (§3.58.6 "level property"). The SBOM also has a problem, so there is one
  result, and no other (§3.58.1 "General"); without it, GitHub code scanning
  takes every earlier problem of the SBOM for solved. A checker with rules gives
  the outcome ``missing`` for each rule that it would check.
* Any other problem concerns the SBOM only, so it is a result.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import re
import uuid
from collections import Counter
from importlib.metadata import PackageNotFoundError, version
from typing import TYPE_CHECKING, Any, NamedTuple
from urllib.parse import quote

from .constants import MATURITY_ADVISORY
from .line_index import find_element_lines

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator, Mapping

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
_VALIDATION_MESSAGE = "spdx.validation-message"
_CONFORMANCE_MESSAGE = "spdx.conformance-message"
_NOT_CONFORMANT = "spdx.not-conformant"
_UNREADABLE = "spdx.unreadable-sbom"

# URI base ids (§3.4.4 "uriBaseId property") and what they stand for: the first
# for an SBOM file under the working directory, the second for any other.
_SOURCE_ROOT = "%SRCROOT%"
_SBOM_DIR = "SBOMDIR"
_BASE_DESCRIPTIONS = {
    _SOURCE_ROOT: "The directory that the checker was run in.",
    _SBOM_DIR: "The directory of the SBOM file.",
}

# Problems that any checker can report, whatever the compliance standard:
# rule id -> (name, level, description, help).
_DOCUMENT_RULES: dict[str, tuple[str, str, str, str]] = {
    _VALIDATION_MESSAGE: (
        "SpdxValidationMessage",
        "error",
        "An SBOM must be valid under its SPDX specification.",
        "Correct the element that the message names, or the tool that made it.",
    ),
    "spdx.unknown-pointer": (
        "SpdxUnknownPointer",
        "error",
        "An SBOM must define every element that its elements link to.",
        "Add the missing element to the SBOM, or remove the link to it.",
    ),
    "spdx.floating-component": (
        "SpdxFloatingComponent",
        "warning",
        "A component that is not connected to the SBOM root is not checked.",
        "Add a relationship that connects the component to the SBOM root.",
    ),
    _CONFORMANCE_MESSAGE: (
        "SpdxConformanceMessage",
        "warning",
        "The compliance check has a remark on the SBOM or on the check itself.",
        "Read the message. If the SBOM does not conform, another result says so.",
    ),
    _NOT_CONFORMANT: (
        "SpdxNotConformant",
        "error",
        "An SBOM must conform to the compliance standard.",
        "Read the other results and messages for the reason.",
    ),
    _UNREADABLE: (
        "SpdxUnreadableSbom",
        "error",
        "An SBOM must be readable, or nothing in it can be checked.",
        "Correct the file, or choose the SBOM specification that it uses.",
    ),
}


class UnmetRequirement(NamedTuple):
    """
    A requirement that an SBOM does not meet, from a checker without rules.

    Attributes:
        element: Identifies what is required, such as ``sha512_hash``.
        what: The same as a noun phrase, for messages.
        component_id: SPDX ID of the component; empty for the document.
        component_name: Name of the component, if known.
    """

    element: str
    what: str
    component_id: str = ""
    component_name: str = ""


def _message(text: str) -> dict[str, str]:
    """
    Build a message object from literal text.

    Args:
        text: The text to show, which may come from the SBOM.

    Returns:
        dict[str, str]: The message, with braces doubled so that they are not
            placeholders (§3.11.5). If the text has ``](``, which every
            embedded link needs, its backslashes and square brackets are
            escaped so that none is a link; elsewhere they may appear
            unescaped (§3.11.6).
    """
    text = text.replace("{", "{{").replace("}", "}}")
    if "](" in text:
        text = re.sub(r"([\\\[\]])", r"\\\1", text)
    return {"text": text}


def _warn_of_link_syntax(run: dict[str, Any]) -> None:
    """
    Log one warning if a message of the run had link syntax.

    Args:
        run: The run. A message that :func:`_message` escaped has an escaped
            ``](``, which no other message has.
    """
    notifications = run["invocations"][0].get("toolExecutionNotifications", [])
    texts = [entry["message"]["text"] for entry in (*run["results"], *notifications)]
    count = sum(r"\](" in text for text in texts)
    if count:
        logging.warning(
            "%d message(s) that have link syntax are shown as plain text in the "
            "SARIF log.",
            count,
        )


# ---- Artifact and locations -----------------------------------------------


class _SbomFile(NamedTuple):
    """
    How the log refers to the SBOM file.

    Attributes:
        path: The path to show, with ``/`` separators; empty if no file.
        base_id: The URI base id that the path is relative to.
        absolute: Matches an absolute path of the file in a text.
        lines: Element ID to the line that defines it, where that is certain.
    """

    path: str
    base_id: str
    absolute: re.Pattern[str]
    lines: Mapping[str, int]

    @property
    def location(self) -> dict[str, Any]:
        """
        Locate the file (§3.4 "artifactLocation object").

        Returns:
            dict[str, Any]: A relative reference, percent-encoded (§3.10.1,
                §3.10.4), and its base id.
        """
        return {"uri": quote(os.fsencode(self.path)), "uriBaseId": self.base_id}

    @property
    def base_ids(self) -> dict[str, Any]:
        """
        Describe the base id (§3.14.14 "originalUriBaseIds property").

        Returns:
            dict[str, Any]: The base id and its description. It has no ``uri``,
                which may be omitted to avoid revealing an absolute path
                (§3.14.14 NOTE 1).
        """
        text = _BASE_DESCRIPTIONS[self.base_id]
        return {self.base_id: {"description": _message(text)}}

    def hide_absolute(self, text: str) -> str:
        """
        Show the path of the file in a text as its location does.

        Args:
            text: A message, such as a parser error.

        Returns:
            str: The text, with each absolute path of the file replaced.
        """
        return self.absolute.sub(lambda _: self.path, text) if self.path else text


def _path_from_working_directory(file: str) -> str | None:
    """
    Get the path of a file relative to the working directory.

    Args:
        file: The path of the file, as given to the checker.

    Returns:
        str | None: The path with symbolic links resolved, or, if that is not
            under the working directory, the path as given, without ``.`` and
            ``..`` segments; ``None`` if neither is under it.
    """
    try:
        absolute, resolved = os.path.abspath(file), os.path.realpath(file)
        root = os.path.realpath(os.getcwd())
        path = os.path.relpath(resolved, root)
    except (OSError, ValueError):  # No working directory, or another drive.
        return None
    if path.split(os.sep, 1)[0] != os.pardir:
        return path
    # Without its ".." segments, a path through a link can name another file
    # (§3.10.2 NOTE 1).
    if os.path.realpath(absolute) != resolved:
        return None
    folder = os.path.dirname(absolute)
    while os.path.realpath(folder) != root:
        if folder == os.path.dirname(folder):
            return None
        folder = os.path.dirname(folder)
    return os.path.relpath(absolute, folder)


def _sbom_file(file: str) -> _SbomFile:
    """
    Decide how the log refers to the SBOM file.

    Args:
        file: The path of the file, as given to the checker; may be empty.

    Returns:
        _SbomFile: The path from the working directory. If the file is not
            under it, the file name only, as a path would need ``..``
            segments, which a consumer should reject (§3.10.2); this is
            logged as a warning.
    """
    paths = {file} if os.path.isabs(file) else set()
    try:
        paths |= {os.path.abspath(file), os.path.realpath(file)}
    except (OSError, ValueError):  # No working directory, or not a valid path.
        pass
    paths |= {repr(path)[1:-1] for path in paths}  # As in error messages.
    # Not a part of a longer path or address.
    names = "|".join(map(re.escape, sorted(paths, key=lambda p: (-len(p), p))))
    pattern = re.compile(rf"(?<![\w./\\-])(?:{names})(?![\w/\\-])")
    lines = find_element_lines(file) if file else {}
    path = _path_from_working_directory(file) if file else ""
    if path is not None:
        return _SbomFile(path.replace(os.sep, "/"), _SOURCE_ROOT, pattern, lines)
    logging.warning(
        "The SBOM is outside the working directory, so the SARIF log locates it "
        "by file name only."
    )
    name = os.path.basename(os.path.normpath(file))
    return _SbomFile(name, _SBOM_DIR, pattern, lines)


def _artifact(
    checker: BaseChecker, sbom_file: _SbomFile, embed_sbom: bool
) -> dict[str, Any]:
    """
    Describe the SBOM file (§3.24 "artifact object").

    Args:
        checker: The checker of the file.
        sbom_file: How the log refers to the file.
        embed_sbom: Whether to include the contents of the file.

    Returns:
        dict[str, Any]: The artifact. The contents are left out, with a
            warning, if the file cannot be read.
    """
    artifact: dict[str, Any] = {
        "location": sbom_file.location,
        "roles": ["analysisTarget"],
    }
    if embed_sbom:
        try:
            with open(checker.file, "rb") as stream:
                data = stream.read()
        except (OSError, ValueError) as exc:
            logging.warning("The SBOM is not embedded in the SARIF log: %s", exc)
            return artifact
        try:
            artifact["contents"] = {"text": data.decode("utf-8")}
        except UnicodeDecodeError:  # §3.3.3 "binary property"
            encoded = base64.b64encode(data).decode("ascii")
            artifact["contents"] = {"binary": encoded}
    return artifact


def _locations(
    sbom_file: _SbomFile, element_id: str = "", kind: str = "element", name: str = ""
) -> list[dict[str, Any]]:
    """
    Locate a result (§3.27.12 "locations property").

    Args:
        sbom_file: How the log refers to the SBOM file.
        element_id: SPDX ID of the element concerned; empty for the document.
        kind: The kind of the element (§3.33.7 "kind property").
        name: Name of the element, if known.

    Returns:
        list[dict[str, Any]]: One location, or none if there is no file and no
            element. The element is identified by its SPDX ID, as the fully
            qualified name of a top-level logical location equals its name
            (§3.33.5); its own name is in the property bag. The line that defines
            it is the region (§3.29.4), if known; without a region, the location
            is the whole file.
    """
    location: dict[str, Any] = {}
    if sbom_file.path:
        location["physicalLocation"] = {
            "artifactLocation": {**sbom_file.location, "index": 0}
        }
        if element_id in sbom_file.lines:
            region = {"startLine": sbom_file.lines[element_id]}
            location["physicalLocation"]["region"] = region
    if element_id or name:
        logical: dict[str, Any] = {"name": element_id or name, "kind": kind}
        if name:
            logical["properties"] = {"elementName": name}
        location["logicalLocations"] = [logical]
    return [location] if location else []


# ---- Problems in the SBOM document ----------------------------------------


def _document_problems(checker: BaseChecker) -> Iterator[tuple[str, str, str, str]]:
    """
    Collect the problems that do not depend on the rules of a standard.

    Args:
        checker: The checker of a parsed SBOM.

    Yields:
        tuple[str, str, str, str]: (rule id, text, SPDX ID of the element or
            an empty string, kind of the element).
    """
    for rule_id, messages in (
        (_VALIDATION_MESSAGE, checker.validation_messages),
        (_CONFORMANCE_MESSAGE, checker.conformance_messages),
    ):
        for message in messages:
            text = message.validation_message
            if text.startswith(MATURITY_ADVISORY):  # See _invocation().
                continue
            element_id = message.context.spdx_id or message.context.parent_id or ""
            # Not every tool shows the location. An ID can start another one.
            whole = rf"(?<![\w.-]){re.escape(element_id)}(?![\w.-])"
            if element_id and not re.search(whole, text):
                text += f" ({element_id})"
            yield rule_id, text, element_id, "element"
    for source, targets in checker.unknown_pointer_edges.items():
        for target in targets:
            text = f"Element '{source}' links to '{target}', which the SBOM does "
            text += "not define."
            yield "spdx.unknown-pointer", text, source, "element"
    for component_id in checker.floating_component_ids:
        text = f"Component '{component_id}' is not connected to the SBOM root, "
        text += "so it was not checked."
        yield "spdx.floating-component", text, component_id, "package"


def _document_level(rule_id: str, text: str) -> str:
    """
    Get the severity of a problem in the SBOM document (§3.27.10 "level property").

    It depends on the problem only, not on the verdict, so that it does not
    change when another problem is solved.

    Args:
        rule_id: A key of ``_DOCUMENT_RULES``.
        text: The text of the problem.

    Returns:
        str: The level of the rule, or ``note`` for an advisory.
    """
    if rule_id == _CONFORMANCE_MESSAGE and text.startswith("Advisory:"):
        return "note"
    return _DOCUMENT_RULES[rule_id][1]


def _document_results(
    checker: BaseChecker, sbom_file: _SbomFile
) -> list[dict[str, Any]]:
    """
    Report the problems that do not depend on the rules of a standard.

    Args:
        checker: The checker of a parsed SBOM.
        sbom_file: How the log refers to the SBOM file.

    Returns:
        list[dict[str, Any]]: One result per problem, sorted, as problems may
            come from unordered collections.
    """
    return [
        {
            "ruleId": rule_id,
            "kind": "fail",
            "level": _document_level(rule_id, text),
            "message": _message(sbom_file.hide_absolute(text)),
            "locations": _locations(sbom_file, element_id, kind),
        }
        for rule_id, text, element_id, kind in sorted(_document_problems(checker))
    ]


def _add_unmet_requirements(
    run: dict[str, Any],
    standard: str,
    unmet: Iterable[UnmetRequirement],
    sbom_file: _SbomFile,
) -> None:
    """
    Add to a run what a checker without rules found missing.

    Args:
        run: The run to add to. Each element that is missing somewhere gets a
            rule, as there is no list of all the requirements.
        standard: The id of the compliance standard.
        unmet: The requirements that are not met.
        sbom_file: How the log refers to the SBOM file.
    """
    rules = {}
    for item in unmet:
        rule_id = f"{standard}.{item.element}"
        text = f"'{standard}' requires {item.what}."
        message = _missing_text(item.what, item.component_id, item.component_name)
        rules[rule_id] = {
            "id": rule_id,
            "name": "".join(map(str.capitalize, re.split(r"[._]", rule_id))),
            "shortDescription": _message(text),
            "fullDescription": _message(text),
            "help": _message(f"Provide {item.what}."),
            "defaultConfiguration": {"level": "error"},
            "properties": {"tags": ["sbom", standard]},
        }
        run["results"].append(
            {
                "ruleId": rule_id,
                "kind": "fail",
                "level": "error",
                "message": _message(sbom_file.hide_absolute(message)),
                "locations": _locations(
                    sbom_file, item.component_id, "package", item.component_name
                ),
            }
        )
    run["tool"]["driver"]["rules"] += rules.values()


def _add_failure(
    run: dict[str, Any], checker: BaseChecker, sbom_file: _SbomFile
) -> None:
    """
    Add an error to a run that has none although the SBOM does not conform.

    Without it, a tool that reads only the results would take the SBOM for a
    conformant one.

    Args:
        run: The run, with all other results.
        checker: The checker with results to report.
        sbom_file: How the log refers to the SBOM file.
    """
    if checker.compliant or any(r["level"] == "error" for r in run["results"]):
        return
    rule_id = _NOT_CONFORMANT
    text = f"The SBOM does not conform to '{checker.compliance_standard}'."
    if not checker.doc:
        rule_id = _UNREADABLE
        text = "The SBOM cannot be read, so nothing in it was checked."
        if checker.parsing_errors:
            text += f" {sbom_file.hide_absolute(checker.parsing_errors[0])}"
    run["results"].append(
        {
            "ruleId": rule_id,
            "kind": "fail",
            "level": "error",
            "message": _message(text),
            "locations": _locations(sbom_file),
        }
    )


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


# ---- Results of rules -----------------------------------------------------


def _missing_text(what: str, component_id: str = "", name: str = "") -> str:
    """
    Say that something is missing.

    Args:
        what: What is missing.
        component_id: SPDX ID of the component; empty if none.
        name: Name of the component, if known.

    Returns:
        str: The sentence, with the ID, as components can have the same name.
    """
    if not component_id and not name:
        return f"The SBOM document is missing {what}."
    known = f"'{name}' ({component_id})" if name and component_id else ""
    return f"Component {known or repr(name or component_id)} is missing {what}."


def _rule_results(
    spec: Spec, rule: SpecRule, result: RuleResult, sbom_file: _SbomFile
) -> list[dict[str, Any]]:
    """
    Report what is missing under a rule (§3.27 "result object").

    Args:
        spec: The standard.
        rule: A rule of the standard.
        result: The result of the rule.
        sbom_file: How the log refers to the SBOM file.

    Returns:
        list[dict[str, Any]]: One result per finding, with the severity of the
            rule. None if nothing is missing, or if the rule is a permission,
            as its absence is not a problem.
    """
    level = spec.severity(rule)
    if result.outcome != "missing" or level == "none":
        return []
    results = []
    for finding in result.findings:
        element, name = finding.component_id, finding.component_name
        if finding.is_document_level:
            element = ""
        text = _missing_text(rule.element_description or rule.slug, element, name)
        results.append(
            {
                "ruleId": result.rule_id,
                "kind": "fail",
                "level": level,
                "message": _message(sbom_file.hide_absolute(finding.note or text)),
                "locations": _locations(sbom_file, element, "package", name),
            }
        )
    return results


def _index_and_fingerprint(run: dict[str, Any]) -> None:
    """
    Complete the results of a run, so that tools can group and track them.

    Each gets the index of its rule, and the partial fingerprint that GitHub code
    scanning reads (§3.27.17 "partialFingerprints property"). It is a hash of the
    file, the rule and the element, and for a problem in the document also the
    message, as an element can have several; but not for an SBOM that cannot be
    read, which has one result, whatever the error.

    GitHub would hash the text at the line of the result instead. That changes
    with any edit of the next few fields, which would reset the other alerts of
    the component, and is the same for all results at the line.

    Args:
        run: The run, with all rules and results.
    """
    index = {rule["id"]: i for i, rule in enumerate(run["tool"]["driver"]["rules"])}
    seen: Counter[str] = Counter()
    for result in run["results"]:
        rule_id = result["ruleId"]
        result["ruleIndex"] = index[rule_id]
        place = (result["locations"] or [{}])[0]
        artifact = place.get("physicalLocation", {}).get("artifactLocation", {})
        element = place.get("logicalLocations", [{}])[0].get("name", "")
        parts = [artifact.get("uri", ""), rule_id, element]
        if rule_id in _DOCUMENT_RULES and rule_id != _UNREADABLE:
            parts.append(result["message"]["text"])
        text = json.dumps(parts)  # Any text, with lone surrogates escaped.
        digest = hashlib.sha256(text.encode("ascii")).hexdigest()[:16]
        seen[digest] += 1
        result["partialFingerprints"] = {
            "primaryLocationLineHash": f"{digest}:{seen[digest]}"
        }


# ---- Log ------------------------------------------------------------------


def _driver() -> dict[str, Any]:
    """
    Describe the tool (§3.19 "toolComponent object").

    Returns:
        dict[str, Any]: The driver, with the rules that every checker has.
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
        "rules": [
            {
                "id": rule_id,
                "name": name,
                "shortDescription": _message(text),
                "fullDescription": _message(text),
                "help": _message(help_text),
                "defaultConfiguration": {"level": level},
                "properties": {"tags": ["sbom"]},
            }
            for rule_id, (name, level, text, help_text) in _DOCUMENT_RULES.items()
        ],
    }


def _invocation(checker: BaseChecker, sbom_file: _SbomFile) -> dict[str, Any]:
    """
    Describe the run of the tool (§3.20 "invocation object").

    Args:
        checker: The checker.
        sbom_file: How the log refers to the SBOM file.

    Returns:
        dict[str, Any]: The invocation. It is not successful if the SBOM was
            not parsed, and then has a notification for each distinct error.
            A remark on the chosen maturity level is about the tool, not the
            SBOM (§3.20.22 "toolConfigurationNotifications property").
            If the user skipped validation, it disables that rule for the run
            (§3.20.5 "ruleConfigurationOverrides property", §3.50.2 "enabled
            property"); by default the rule is enabled.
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
            for error in dict.fromkeys(map(sbom_file.hide_absolute, errors))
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
    if not checker.validate:
        index = list(_DOCUMENT_RULES).index(_VALIDATION_MESSAGE)
        invocation["ruleConfigurationOverrides"] = [
            {
                "descriptor": {"id": _VALIDATION_MESSAGE, "index": index},
                "configuration": {"enabled": False},
            }
        ]
    return invocation


def _add_rules(
    run: dict[str, Any],
    checker: BaseChecker,
    spec: Spec,
    outcomes: Mapping[str, RuleResult],
    sbom_file: _SbomFile,
) -> None:
    """
    Add the rules of a standard, their categories and their results to a run.

    A rule that the maturity level of the run turns on is off by default, so the
    invocation overrides its configuration (§3.20.5
    "ruleConfigurationOverrides property").

    Args:
        run: The run to add to.
        checker: The checker with results to report.
        spec: The standard that the checker evaluates.
        outcomes: Rule id to its result, for every rule of ``spec``.
        sbom_file: How the log refers to the SBOM file.
    """
    driver = run["tool"]["driver"]
    overrides = []
    for rule in spec.emitted_rules():
        result = outcomes[spec.rule_id(rule)]
        checked = result.outcome not in ("out-of-scope", "not-checked")
        if checked and rule.maturity > 0:
            reference = {"id": result.rule_id, "index": len(driver["rules"])}
            overrides.append(
                {"descriptor": reference, "configuration": {"enabled": True}}
            )
        driver["rules"].append(_descriptor(spec, rule, checked))
        if checker.doc:
            run["results"] += _rule_results(spec, rule, result, sbom_file)
    if overrides:
        invocation = run["invocations"][0]
        invocation.setdefault("ruleConfigurationOverrides", []).extend(overrides)
    if spec.taxonomies.category:  # §3.14.8 "taxonomies property"
        run["taxonomies"] = [_taxonomy(spec)]
        driver["supportedTaxonomies"] = [_taxonomy_ref(spec)]


def report_sarif(
    checker: BaseChecker,
    spec: Spec | None = None,
    rule_results: Mapping[str, RuleResult] | None = None,
    unmet: Iterable[UnmetRequirement] = (),
    embed_sbom: bool = False,
) -> dict[str, Any]:
    """
    Build a SARIF 2.1.0 log (§3.13 "sarifLog object").

    The same SBOM at the same path under the working directory gives the same
    log, apart from text of the SBOM parsers: an error message can have the
    relative path of the file as given, or the address of an object, and an
    element ID can have the directory of an SPDX 2 RDF/XML file. The log has no
    other absolute path of the file.

    Args:
        checker: The checker with results to report.
        spec: The standard that the checker evaluates, if it is rule-based.
        rule_results: Rule id to its result, for every rule of ``spec``.
        unmet: What is missing, if there is no ``spec``.
        embed_sbom: Whether to include the contents of the SBOM file
            (§3.24.8 "contents property").

    Returns:
        dict[str, Any]: The log, with JSON types only.
    """
    outcomes = rule_results or {}
    sbom_file = _sbom_file(checker.file)
    driver = _driver()
    results: list[dict[str, Any]] = []
    properties: dict[str, Any] = {
        "conformant": checker.compliant,
        "complianceStandard": checker.compliance_standard,
        "sbomSpec": checker.sbom_spec,
        "sbomName": checker.sbom_name or "",
        "componentsEvaluated": checker.components_evaluated,
    }
    run: dict[str, Any] = {
        "tool": {"driver": driver},
        "invocations": [_invocation(checker, sbom_file)],
        "columnKind": "unicodeCodePoints",
        "results": results,
        "properties": properties,
    }
    if checker.file:
        run["artifacts"] = [_artifact(checker, sbom_file, embed_sbom)]
        run["originalUriBaseIds"] = sbom_file.base_ids
    if checker.doc:
        results += _document_results(checker, sbom_file)
    if spec is not None:
        properties["maturityTarget"] = checker.maturity
        properties["ruleOutcomes"] = {k: v.outcome for k, v in outcomes.items()}
        _add_rules(run, checker, spec, outcomes, sbom_file)
    elif checker.doc:
        _add_unmet_requirements(run, checker.compliance_standard, unmet, sbom_file)
    _add_failure(run, checker, sbom_file)
    _index_and_fingerprint(run)
    _warn_of_link_syntax(run)
    return {"version": _SARIF_VERSION, "$schema": _SARIF_SCHEMA, "runs": [run]}
