# SPDX-FileCopyrightText: 2024-2025 SPDX contributors
# SPDX-FileType: SOURCE
# SPDX-License-Identifier: Apache-2.0

"""NTIA Minimum Elements checking functionality."""

from __future__ import annotations

import warnings

from .rule_based_checker import RuleBasedChecker


class NTIAChecker(RuleBasedChecker):
    """
    NTIA Minimum Elements check.

    The requirements are the rules of ``rules/ntia.yaml``. "Other Unique
    Identifiers" is one of the minimum elements, so ``MIN_ELEMENTS`` has it, but
    a recommendation: an SBOM without it can conform (NTIA 2021 IV. Minimum
    Elements > Data Fields).

    See:
        https://www.ntia.gov/report/2021/minimum-elements-software-bill-materials-sbom
    """

    MIN_ELEMENTS = ["name", "version", "identifier", "supplier"]

    _ELEMENT_ORDER = (
        "name",
        "version",
        "unique_identifier",
        "supplier",
        "author",
        "timestamp",
        "dependency_relationship",
    )

    def __init__(  # pylint: disable=too-many-arguments,too-many-positional-arguments
        self,
        file: str,
        validate: bool = True,
        compliance: str = "ntia",
        sbom_spec: str = "spdx2",
        maturity: int | str = 0,
    ) -> None:
        """
        Initialize the NTIA Minimum Element Checker.

        Args:
            file (str): The name of the file to be checked.
            validate (bool): Whether to validate the file.
            compliance (str): The compliance standard to be used.
            sbom_spec (str): The SBOM specification to be used.
            maturity (int | str): The maturity level to check. NTIA has only
                the baseline, 0.

        Raises:
            ValueError: If ``compliance`` is not ``ntia``, ``sbom_spec`` is not
                supported, or ``maturity`` is not the baseline.
        """
        if compliance not in {"ntia"}:
            raise ValueError("Only NTIA Minimum Element compliance is supported.")

        super().__init__(
            file=file,
            validate=validate,
            compliance=compliance,
            sbom_spec=sbom_spec,
            maturity=maturity,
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
