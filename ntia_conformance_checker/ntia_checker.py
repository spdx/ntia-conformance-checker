# SPDX-FileCopyrightText: 2024-2025 SPDX contributors
# SPDX-FileType: SOURCE
# SPDX-License-Identifier: Apache-2.0

"""NTIA Minimum Elements checking functionality."""

from __future__ import annotations

import warnings
from typing import TYPE_CHECKING

from .base_checker import BaseChecker

if TYPE_CHECKING:
    from collections.abc import Iterable


class NTIAChecker(BaseChecker):
    """
    NTIA Minimum Elements check.

    See:
        https://www.ntia.gov/report/2021/minimum-elements-software-bill-materials-sbom
    """

    MIN_ELEMENTS = ["name", "version", "identifier", "supplier"]

    def __init__(
        self,
        file: str,
        validate: bool = True,
        compliance: str = "ntia",
        sbom_spec: str = "spdx2",
        component_id_types: Iterable[str] | None = None,
    ) -> None:
        """
        Initialize the NTIA Minimum Element Checker.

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

        if compliance not in {"ntia"}:
            raise ValueError("Only NTIA Minimum Element compliance is supported.")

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
            ("SBOM author name provided?", self.doc_author),
            ("SBOM creation timestamp provided?", self.doc_timestamp),
            ("Dependency relationships provided?", self.dependency_relationships),
        ]

    def check_compliance(self) -> bool:
        """Check overall compliance with NTIA minimum elements."""
        return all(
            [
                self.doc_author,
                self.doc_timestamp,
                self.dependency_relationships,
                self._all_provided(self.components_without_names),
                self._all_provided(self.components_without_versions),
                self._all_provided(self.components_without_identifiers),
                self._all_provided(self.components_without_suppliers),
                not self.validation_messages,
                self._all_referenced_elements_defined(),
            ]
        )

    def check_ntia_minimum_elements_compliance(self) -> bool:
        """Check overall compliance with NTIA minimum elements.

        This method is kept for backward compatibility.
        Please consider using check_compliance() instead."""
        warnings.warn(
            "NTIAChecker.check_ntia_minimum_elements_compliance is deprecated; "
            "use check_compliance() instead.",
            DeprecationWarning,
            stacklevel=2,
        )
        return self.check_compliance()
