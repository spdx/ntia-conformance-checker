# SPDX-FileContributor: Arthit Suriyawongkul
# SPDX-FileCopyrightText: 2026-present SPDX contributors
# SPDX-FileType: SOURCE
# SPDX-License-Identifier: Apache-2.0

"""
SARIF report.

Clause numbers are those of SARIF 2.1.0 incorporating Errata 01:
https://docs.oasis-open.org/sarif/sarif/v2.1.0/errata01/os/sarif-v2.1.0-errata01-os-complete.html

Every checker reports the tool and the verdict.

If the SBOM cannot be parsed, the run failed: each error is a notification
(§3.58.6 "level property").
"""

from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .base_checker import BaseChecker

_SARIF_VERSION = "2.1.0"
_SARIF_SCHEMA = "https://json.schemastore.org/sarif-2.1.0.json"
_TOOL_NAME = "ntia-conformance-checker"
_TOOL_URI = "https://github.com/spdx/ntia-conformance-checker"

# Notifications, in the order that the driver describes them.
_PARSING_ERROR = "spdx.parsing-error"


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
    return invocation


def report_sarif(checker: BaseChecker) -> dict[str, Any]:
    """
    Build a SARIF 2.1.0 log (§3.13 "sarifLog object").

    Args:
        checker: The checker with results to report.

    Returns:
        dict[str, Any]: The log, with JSON types only.
    """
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
    return {"version": _SARIF_VERSION, "$schema": _SARIF_SCHEMA, "runs": [run]}
