# SPDX-FileContributor: Arthit Suriyawongkul
# SPDX-FileCopyrightText: 2026-present SPDX contributors
# SPDX-FileType: SOURCE
# SPDX-License-Identifier: Apache-2.0

"""Shared data types for the declarative-rules engine.

* :class:`Finding` -- one occurrence of a rule violation, format-agnostic.
  Probes yield ``Finding`` objects; the SARIF / JSON / text emitters
  convert them to their output shape.

* :class:`RuleResult` -- the :data:`Outcome` of one rule on one SBOM, with
  its findings.

* :class:`SbomResult` -- the results of one SBOM of a document with several.

* ``ELEMENT_IDS`` -- the canonical, presence-oriented vocabulary used
  throughout YAML rules, probes, and ``BaseChecker`` accessors.  Singular,
  spec-aligned names.  *Document-level* and *component-level* checks use
  the **same** vocabulary because the rule concept is the same (the
  element must be present).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True, kw_only=True)
class Finding:
    """One occurrence of a rule violation.

    ``component_id`` is the SPDX-style identifier (e.g. ``"SPDXRef-Pkg-foo"``)
    for component-level findings, or the literal string ``"document"`` for
    document-level findings.  In the results of a document with several SBOMs,
    it is the SPDX ID of the SBOM instead, unless the document as a whole and
    all its SBOMs have the finding.

    ``component_name`` is the human-readable name when known (empty string
    for document-level findings or anonymous components).

    ``note`` is an optional, finding-specific message that overrides the
    rule's default warning text.  Most probes leave it empty so the rule's
    :attr:`SpecRule.warning` flows through to output.
    """

    component_id: str
    component_name: str = ""
    note: str = ""

    @property
    def is_document_level(self) -> bool:
        """True if this finding is about the SBOM document, not a component."""
        return self.component_id == "document"


Outcome = Literal["present", "missing", "not-applicable", "out-of-scope", "not-checked"]
"""Result of one rule on one SBOM.

* ``present`` / ``missing`` -- the rule was checked and nothing / something is
  missing. A rule is also ``missing`` if the SBOM could not be parsed or has
  no component to check.
* ``not-applicable`` -- the standard does not cover the SBOM's specification
  (:attr:`Spec.sbom_specs`).
* ``out-of-scope`` -- the rule is above the evaluated maturity level.
* ``not-checked`` -- the checker has no check for the rule
  (:attr:`SpecRule.status` is not ``active``), whatever the maturity level
  and the SBOM's specification.
"""


@dataclass(frozen=True, kw_only=True)
class RuleResult:
    """The :data:`Outcome` of one rule and the findings behind it.

    ``findings`` is empty unless the outcome is ``missing``.
    """

    rule_id: str
    outcome: Outcome
    findings: tuple[Finding, ...] = ()


@dataclass(frozen=True, kw_only=True)
class SbomResult:
    """The verdict and the rule results of one SBOM of a document with several."""

    compliant: bool
    rule_results: dict[str, RuleResult]


# Canonical element-id vocabulary.  These strings appear verbatim in YAML
# rules, on probe ``params``, and in SARIF ``rule.properties.elementId``.
# Choose them carefully -- they are public contract.
COMPONENT_ELEMENT_IDS: frozenset[str] = frozenset(
    {
        "name",
        "version",
        "unique_identifier",
        "supplier",
        "concluded_license",
        "copyright_notice",
        "cryptographic_hash",
        "relationship",
    }
)
"""Elements checked for presence on each component."""

DOCUMENT_ELEMENT_IDS: frozenset[str] = frozenset(
    {
        "author",
        "timestamp",
        "spec_version",
        "dependency_relationship",
        "primary_component",
        "sbom_type",
    }
)
"""Elements checked for presence on the SBOM as a whole."""

ELEMENT_IDS: frozenset[str] = COMPONENT_ELEMENT_IDS | DOCUMENT_ELEMENT_IDS
