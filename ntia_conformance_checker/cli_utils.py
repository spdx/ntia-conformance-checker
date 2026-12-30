# SPDX-FileCopyrightText: 2025 SPDX contributors
# SPDX-FileType: SOURCE
# SPDX-License-Identifier: Apache-2.0

"""Utilities for CLI."""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import logging
import os
import re
import sys
from html import escape
from importlib.metadata import version
from typing import TYPE_CHECKING, Any

import rfc8785
from spdx_tools.spdx.parser.error import SPDXParsingError
from spdx_tools.spdx.parser.parse_anything import parse_file as parse_spdx2_file

from .constants import (
    DEFAULT_COMPLIANCE_STANDARD,
    DEFAULT_SBOM_SPEC,
    DEPRECATED_COMPLIANCE_STANDARDS,
    SUPPORTED_COMPLIANCE_STANDARDS,
    SUPPORTED_COMPLIANCE_STANDARDS_DESC,
    SUPPORTED_SBOM_SPECS,
    SUPPORTED_SBOM_SPECS_DESC,
    SUPPORTED_SPDX_VERSIONS,
)

if TYPE_CHECKING:
    from .base_checker import BaseChecker

# Advertised report output types (shown in --help / README).
_OUTPUT_CHOICES = {
    "print": "Report in regular text format",
    "json": "Report in JSON format",
    "html": "Report in HTML format",
    "sarif": "Report in SARIF 2.1.0 format",
    "sarif-sbom": "Report in SARIF 2.1.0 format, with the SBOM embedded",
    "none": "No report",
}

# Undocumented alias for backward compatibility. Not in _OUTPUT_CHOICES
# because "quiet" is the log-verbosity flag (-q/--quiet).
_OUTPUT_ALIASES = {"quiet": "none"}


def get_parsed_args() -> argparse.Namespace:
    """Parse command line arguments."""

    epilog_text = (
        "choices:\n"
        "  SBOM specifications (for --sbom-spec):\n"
        + "\n".join(
            f"    {k:<11} {v}" for k, v in sorted(SUPPORTED_SBOM_SPECS_DESC.items())
        )
        + "\n\n"
        "  Compliance standards (for --comply):\n"
        + "\n".join(
            f"    {k:<11} {v}"
            for k, v in sorted(SUPPORTED_COMPLIANCE_STANDARDS_DESC.items())
        )
        + "".join(
            f"\n    {k:<11} Deprecated; use {v}"
            for k, v in sorted(DEPRECATED_COMPLIANCE_STANDARDS.items())
        )
        + "\n\n"
        "  Report output types (for --output):\n"
        + "\n".join(f"    {k:<11} {v}" for k, v in sorted(_OUTPUT_CHOICES.items()))
        + "\n\n"
        "Examples:\n"
        "  sbomcheck sbom.spdx\n"
        "  sbomcheck -s spdx3 -c fsct3 -v sbom.json\n"
        "  sbomcheck sbom.yaml --output json --output-file report.json\n"
    )

    parser = argparse.ArgumentParser(
        description="Check if an SPDX SBOM complies with a compliance standard.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=epilog_text,
    )
    parser.add_argument(
        "file", metavar="PATH", nargs="?", help="Filepath for SBOM input"
    )
    parser.add_argument(
        "--file",  # for backward compatibility
        dest="file_opt",
        help=argparse.SUPPRESS,  # hide from help
    )
    parser.add_argument(
        "-s",
        "--sbom-spec",
        choices=sorted(SUPPORTED_SBOM_SPECS),
        default=DEFAULT_SBOM_SPEC,
        help=(
            "SBOM specification of the input file; see below for details "
            f"[default: {DEFAULT_SBOM_SPEC}]"
        ),
    )
    parser.add_argument(
        "-c",
        "--comply",
        choices=sorted(
            SUPPORTED_COMPLIANCE_STANDARDS | set(DEPRECATED_COMPLIANCE_STANDARDS)
        ),
        default=DEFAULT_COMPLIANCE_STANDARD,
        help=(
            "Compliance standards to check against; see below for details "
            f"[default: {DEFAULT_COMPLIANCE_STANDARD}]"
        ),
    )
    parser.add_argument(
        "--conform",  # alias of --comply
        dest="comply",
        choices=sorted(
            SUPPORTED_COMPLIANCE_STANDARDS | set(DEPRECATED_COMPLIANCE_STANDARDS)
        ),
        help=argparse.SUPPRESS,  # hide from help
    )
    parser.add_argument(
        "-m",
        "--mature",
        dest="maturity",
        metavar="LEVEL",
        default="0",
        help=(
            "Maturity level of the compliance standard to check up to, as a "
            "number or an id; 0 is the baseline [default: 0]"
        ),
    )
    parser.add_argument(
        "-k",
        "--skip-validation",
        action="store_true",
        default=False,
        help="Skip validation",
    )
    parser.add_argument(
        "-r",
        "--output",
        metavar="TYPE",
        default="print",
        help="Report output type; see below for details [default: print]",
    )
    parser.add_argument(
        "-o",
        "--output-file",
        metavar="PATH",
        help="Filepath for report output; if omitted, prints to console",
    )
    parser.add_argument(
        "--output_path",  # for backward compatibility
        dest="output_file",
        help=argparse.SUPPRESS,  # hide from help
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="count",
        default=0,
        help="Increase log verbosity: -v = info, -vv = debug",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        default=False,
        help="Set log verbosity to debug (same as -vv)",
    )
    parser.add_argument(
        "-q",
        "--quiet",
        action="store_true",
        default=False,
        help="Quiet logs: show errors only",
    )
    parser.add_argument(
        "-V",
        "--version",
        action="store_true",
        help="Display version of sbomcheck",
    )

    args = parser.parse_args()

    # Normalise the report output type: map undocumented aliases and validate.
    if args.output in _OUTPUT_ALIASES:
        args.output = _OUTPUT_ALIASES[args.output]
    if args.output not in _OUTPUT_CHOICES:
        parser.error(
            f"argument -r/--output: invalid choice: {args.output!r} "
            f"(choose from {', '.join(sorted(_OUTPUT_CHOICES))})"
        )

    if getattr(args, "file_opt", None):
        args.file = args.file_opt

    if not args.file:
        if args.version:
            print(version("ntia-conformance-checker"))
            sys.exit(0)
        parser.print_help()
        sys.exit(0)

    return args


def get_spdx_version(file: str, sbom_spec: str = "spdx2") -> tuple[int, int] | None:
    """
    Detect the SPDX version of the SBOM file.

    XLS file format is not supported.

    Args:
        file (str): The name of the file to be checked.
        sbom_spec (str): The SBOM specification hint, the function will try to
                         use the appropriate parser first.

    Returns:
        tuple[int, int] | None: The SPDX major.minor version of the SBOM.
                                E.g. (2, 3) for version 2.3.
                                Returns None if the version cannot be determined.
    """
    if file.lower().endswith((".xls", ".xlsx")):
        logging.debug("Detect SPDX version: Excel file format is not supported")
        return None

    # Try parsing the file with spdx_tools first
    if sbom_spec == "spdx2":
        try:
            doc = parse_spdx2_file(file)
            ver = getattr(doc.creation_info, "spdx_version", None)
            if isinstance(ver, str) and (m := re.search(r"SPDX-(\d+)\.(\d+)", ver)):
                return int(m.group(1)), int(m.group(2))
        except (SPDXParsingError, ValueError, TypeError, OSError) as exc:
            logging.debug("Detect SPDX version: spdx_tools parser failed: %s", exc)
        except Exception as exc:  # pylint: disable=broad-except
            logging.debug(
                "Detect SPDX version: spdx_tools parser unexpected error: %s", exc
            )

    # Fallback to inspecting file content
    try:
        with open(file, "r", encoding="utf-8") as f:
            content = f.read()
            return _parse_spdx_version_from_content(content)
    except (OSError, UnicodeDecodeError) as exc:
        logging.debug("Detect SPDX version: Could not read file: %s", exc)
        return None


def _parse_spdx_version_from_content(content: str) -> tuple[int, int] | None:
    """Parse SPDX version from file content using regular expressions."""
    # Match MAJOR.MINOR.PATCH version
    patterns = [
        re.compile(
            r"^\s*SPDXVersion\s*:\s*SPDX-(\d+)\.(\d+)(\.(\d+))?", re.MULTILINE
        ),  # SPDX 2 tag:value # SPDXVersion: SPDX-2.2
        re.compile(
            r"['\"]spdxVersion['\"]\s*:\s*['\"]SPDX-(\d+)\.(\d+)(\.(\d+))?"
        ),  # SPDX 2 JSON # "spdxVersion": "SPDX-2.2.1"
        re.compile(
            r"^\s*spdxVersion\s*:\s*['\"]?SPDX-(\d+)\.(\d+)(\.(\d+))?", re.MULTILINE
        ),  # SPDX 2 YAML # spdxVersion: 'SPDX-2.2' or spdxVersion: SPDX-2.2
        re.compile(
            r"<spdxVersion>\s*SPDX-(\d+)\.(\d+)(\.(\d+))?\s*</spdxVersion>"
        ),  # SPDX 2 XML # <spdxVersion>SPDX-2.2</spdxVersion>
        re.compile(
            r"[:<]specVersion>\s*SPDX-(\d+)\.(\d+)(\.(\d+))?\s*<"
        ),  # SPDX 2 RDF XML # <spdx:specVersion>SPDX-2.2</spdx:specVersion>
        re.compile(
            r"[\'\"]@context[\'\"]\s*:\s*[\'\"]https?://spdx\.org/rdf/(\d+)\.(\d+)(\.(\d+))?/"
        ),  # SPDX 3 JSON-LD # "@context": "https://spdx.org/rdf/3.0/spdx-context.jsonld"
    ]
    for pat in patterns:
        if m := pat.search(content):
            return int(m.group(1)), int(m.group(2))  # Returns (MAJOR, MINOR)
    return None


def get_sbom_spec(file: str, sbom_spec: str) -> str:
    """Detect SBOM specification from file content."""
    detected_sbom_spec: str = ""

    if sbom_spec not in SUPPORTED_SBOM_SPECS:
        logging.error(
            "Unsupported SBOM specification: %s. Supported: %s",
            sbom_spec,
            ", ".join(sorted(SUPPORTED_SBOM_SPECS)),
        )
        return ""

    if not os.path.isfile(file):
        logging.error("File not found: %s", file)
        return ""

    if sbom_spec.startswith("spdx"):
        spdx_version: tuple[int, int] | None = get_spdx_version(
            file, sbom_spec=sbom_spec
        )
        if not spdx_version:
            logging.error("Could not determine SPDX version from SBOM.")
            return ""
        logging.debug("Detected SPDX version: %d.%d", spdx_version[0], spdx_version[1])

        if spdx_version not in SUPPORTED_SPDX_VERSIONS:
            logging.error(
                "Unsupported SPDX version: %d.%d. Supported: %s",
                spdx_version[0],
                spdx_version[1],
                ", ".join(
                    f"{maj}.{min}" for maj, min in sorted(SUPPORTED_SPDX_VERSIONS)
                ),
            )
            return ""

        match spdx_version[0]:
            case 3:
                detected_sbom_spec = "spdx3"
            case 2:
                detected_sbom_spec = "spdx2"

    return detected_sbom_spec


def _print_text_output(
    sbom: BaseChecker, *, output_file: str | None, verbose: bool
) -> bool:
    """Print the text report, or write it to output_file when given."""
    if not output_file:
        sbom.print_table_output(verbose=verbose)
        if verbose:
            sbom.print_components_missing_info()
        return True
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        sbom.print_table_output(verbose=verbose)
        if verbose:
            sbom.print_components_missing_info()
    try:
        with open(
            output_file, "w", encoding="utf-8", errors="backslashreplace"
        ) as outfile:
            outfile.write(buffer.getvalue())
    except OSError as exc:
        logging.error("Could not write text output file: %s", exc)
        return False
    return True


def _print_sarif_output(
    sbom: BaseChecker, *, output_file: str | None, embed_sbom: bool
) -> bool:
    """
    Print the SARIF report, or write it to output_file when given.

    Keys are not sorted: SARIF 2.1.0 §3.13.2 "version property" should appear
    first.

    Args:
        sbom: The checker with results to report.
        output_file: The file to save the report to, or None to print it.
        embed_sbom: Whether to include the contents of the SBOM file.

    Returns:
        bool: False if the report file could not be written, otherwise True.
    """
    text = json.dumps(sbom.output_sarif(embed_sbom=embed_sbom), indent=2)
    if not output_file:
        print(text)
        return True
    try:
        with open(output_file, "w", encoding="utf-8") as outfile:
            outfile.write(text + "\n")
    except OSError as exc:
        logging.error("Could not write SARIF output file: %s", exc)
        return False
    return True


def print_output(
    sbom: BaseChecker, *, output_type: str, output_file: str | None, verbose: bool
) -> bool:
    """
    Print or save the output report.

    A JSON report saved to a file is RFC 8785 canonical. A JSON report
    printed to stdout is indented, with keys sorted.

    Args:
        sbom: The checker with results to report.
        output_type: The report format, e.g. ``json`` or ``html``.
        output_file: The file to save the report to, or None to print it.
        verbose: Whether to include more details in a printed report.

    Returns:
        bool: False if the report file could not be written, otherwise True.
    """
    match output_type:
        case "print":
            return _print_text_output(sbom, output_file=output_file, verbose=verbose)

        case "json":
            result_dict: dict[str, Any] = sbom.output_json()
            if output_file:
                try:
                    canonical = rfc8785.dumps(result_dict)
                    with open(output_file, "wb") as outfile:
                        outfile.write(canonical)
                except (OSError, rfc8785.CanonicalizationError) as exc:
                    logging.error("Could not write JSON output file: %s", exc)
                    return False
            else:
                print(json.dumps(result_dict, indent=2, sort_keys=True))

        case "sarif" | "sarif-sbom":
            return _print_sarif_output(
                sbom, output_file=output_file, embed_sbom=output_type == "sarif-sbom"
            )

        case "html":
            html_output = sbom.output_html()
            if output_file:
                try:
                    # A lone surrogate from the SBOM is not valid UTF-8; write
                    # it as a backslash escape instead of failing.
                    with open(
                        output_file, "w", encoding="utf-8", errors="backslashreplace"
                    ) as outfile:
                        # Put a simple HTML wrapper around the HTML report snippet
                        outfile.write(
                            "<!DOCTYPE html>\n"
                            "<html>\n"
                            "<head>\n"
                            "  <title>SBOM Conformance Report</title>\n"
                            '  <meta charset="utf-8" />\n'
                            "</head>\n"
                            "<body>\n"
                            "<h1>SBOM Conformance Report</h1>\n"
                        )
                        outfile.write(f"<p>Filename: {escape(sbom.file)}</p>\n")
                        outfile.write(html_output)
                        outfile.write("\n</body>\n</html>\n")
                except OSError as exc:
                    logging.error("Could not write HTML output file: %s", exc)
                    return False
            else:
                print(html_output)

    # "none" (and its alias "quiet") emit no report.
    return True
