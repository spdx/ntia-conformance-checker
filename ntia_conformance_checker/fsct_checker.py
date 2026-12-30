# SPDX-FileCopyrightText: 2024-2025 SPDX contributors
# SPDX-FileType: SOURCE
# SPDX-License-Identifier: Apache-2.0

"""FSCT Common BOM checking functionality."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .base_checker import BaseChecker

if TYPE_CHECKING:
    from collections.abc import Iterable


class FSCT3Checker(BaseChecker):
    """FSCTv3 checker.

    A set of Baseline Attributes is defined in Section 2.2 of
    Framing Software Component Transparency:
    Establishing a Common Software Bill of Materials (SBOM) Third Edition.

    There are three maturity levels (Minimum Expected, Recommended Practice,
    and Aspirational Goal) for content provided in Attribute entries.

    This checker currently only checks for Minimum Expected maturity level.

    See:
        https://www.cisa.gov/resources-tools/resources/framing-software-component-transparency-2024
    """

    MIN_ELEMENTS = [
        "name",
        "version",
        "identifier",
        "supplier",
        "concluded_license",
        "copyright_text",
    ]

    def __init__(
        self,
        file: str,
        validate: bool = True,
        compliance: str = "fsct3-min",
        sbom_spec: str = "spdx2",
        component_id_types: Iterable[str] | None = None,
    ) -> None:
        """
        Initialize the FSCTv3 checker.

        Args:
            file (str): The name of the file to be checked.
            validate (bool): Whether to validate the file.
            compliance (str): The compliance standard to be used.
            sbom_spec (str): The SBOM specification to be used.
            component_id_types (Iterable[str] | None): Identifier types accepted
                as a component ID. If ``None``, the SPDX ID is required.
        """
        super().__init__(
            file=file,
            validate=validate,
            compliance=compliance,
            sbom_spec=sbom_spec,
            component_id_types=component_id_types,
        )

        if compliance not in {"fsct3-min"}:
            raise ValueError("Only FSCTv3 Minimum Expected compliance is supported.")

        if self.doc:
            self.compliant = self.check_compliance()

        self.table_elements = [
            (
                "All component names provided?",
                self._all_provided(self.components_without_names),
            ),
            (
                "All component versions provided?",
                self._all_provided(self.components_without_versions),
            ),
            (
                "All component identifiers provided?",
                self._all_provided(self.components_without_identifiers),
            ),
            (
                "All component suppliers provided?",
                self._all_provided(self.components_without_suppliers),
            ),
            (
                "All component concluded license provided?",
                self._all_provided(self.components_without_concluded_licenses),
            ),
            (
                "All component copyright notice provided?",
                self._all_provided(self.components_without_copyright_texts),
            ),
            ("SBOM author name provided?", self.doc_author),
            ("SBOM creation timestamp provided?", self.doc_timestamp),
            (
                "SBOM generation context (SBOM type) provided?",
                bool(self.sbom_gen_context),
            ),
            ("Dependency relationships provided?", self.dependency_relationships),
        ]

    def check_compliance(self) -> bool:
        """Check overall compliance with FSCTv3 Minimum Expected"""
        return all(
            [
                self.doc_author,
                self.doc_timestamp,
                self.dependency_relationships,
                # FSCT 3rd ed. §2.2.1.3 "Type" calls the type optional ("an
                # aspirational goal"); it is required here, for every SBOM
                # (stricter, see README).
                bool(self.sbom_gen_context),
                self._all_provided(self.components_without_names),
                self._all_provided(self.components_without_versions),
                self._all_provided(self.components_without_identifiers),
                self._all_provided(self.components_without_suppliers),
                self._all_provided(self.components_without_concluded_licenses),
                self._all_provided(self.components_without_copyright_texts),
                not self.validation_messages,
                self._all_referenced_elements_defined(),
            ]
        )
