# SPDX-FileContributor: Arthit Suriyawongkul
# SPDX-FileCopyrightText: 2026-present SPDX contributors
# SPDX-FileType: SOURCE
# SPDX-License-Identifier: Apache-2.0

"""Find the lines of an SBOM file that define its elements."""

from __future__ import annotations

import json
import re
from collections import defaultdict

# Where each serialization gives the ID of the element that it describes.
_JSON_ID = re.compile(r'"(?:SPDXID|spdxId|@id)"\s*:\s*("(?:[^"\\]|\\.)*")')
_XML_ID = re.compile(r"<SPDXID>([^<]*)</SPDXID>")
_TEXT_ID = re.compile(r"\s*(?:-\s+)?SPDXID:\s*([\"']?)(\S+)\1\s*$")  # Tag-value, YAML


def _ids(line: str) -> set[str]:
    """
    Get the element IDs that a line defines.

    Args:
        line: A line of the file.

    Returns:
        set[str]: The IDs, without those of blank nodes.
    """
    ids = {element_id.strip() for element_id in _XML_ID.findall(line)}
    for literal in _JSON_ID.findall(line):
        try:
            ids.add(json.loads(literal))
        except ValueError:
            continue
    if match := _TEXT_ID.match(line):
        ids.add(match[2])
    return {element_id for element_id in ids if not element_id.startswith("_:")}


def find_element_lines(file: str) -> dict[str, int]:
    """
    Find the line that defines each element of an SBOM file.

    Args:
        file: The path of the file.

    Returns:
        dict[str, int]: Element ID to its line, counted from 1. It leaves out an
            element that is defined on several lines, or on a line that defines
            another one too, as in JSON without line breaks: the line does not
            tell which element is meant. It is empty if the file cannot be read.
            SPDX 2 RDF/XML is not supported.
    """
    lines: defaultdict[str, list[int]] = defaultdict(list)
    try:
        # Lines end as SARIF 2.1.0 §3.14.26 "newlineSequences property" has it.
        with open(file, encoding="utf-8-sig", errors="replace", newline="\n") as stream:
            for number, line in enumerate(stream, start=1):
                ids = _ids(line)
                for element_id in ids:
                    lines[element_id].append(number if len(ids) == 1 else 0)
    except (OSError, ValueError):
        return {}
    return {k: v[0] for k, v in lines.items() if len(v) == 1 and v[0]}
