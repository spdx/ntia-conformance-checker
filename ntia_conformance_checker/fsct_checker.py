# SPDX-FileCopyrightText: 2024-2025 SPDX contributors
# SPDX-FileType: SOURCE
# SPDX-License-Identifier: Apache-2.0

"""FSCT Common BOM checking functionality."""

from __future__ import annotations

from .constants import resolve_compliance_standard
from .registry import resolve_maturity
from .rule_based_checker import RuleBasedChecker


class FSCT3Checker(RuleBasedChecker):
    """FSCTv3 checker.

    A set of Baseline Attributes is defined in Section 2.2 of
    Framing Software Component Transparency:
    Establishing a Common Software Bill of Materials (SBOM) Third Edition.

    There are three maturity levels for content provided in Attribute entries:
    Minimum Expected (0, ``minimum``), Recommended Practice (1,
    ``recommended``) and Aspirational Goal (2, ``aspirational``); see
    FSCT 3rd ed. §2.2 "Baseline Attributes".

    The requirements are the rules of ``rules/fsct3.yaml``. All its active
    rules are at level 0, so the higher levels check the same requirements.
    The SBOM type is a recommendation (§2.2.1.3 "Type"): an SBOM without it can
    conform.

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

    _ELEMENT_ORDER = (
        "name",
        "version",
        "unique_identifier",
        "supplier",
        "concluded_license",
        "copyright_notice",
        "author",
        "timestamp",
        "sbom_type",
        "dependency_relationship",
    )

    def __init__(  # pylint: disable=too-many-arguments,too-many-positional-arguments
        self,
        file: str,
        validate: bool = True,
        compliance: str = "fsct3",
        sbom_spec: str = "spdx2",
        maturity: int | str = 0,
    ) -> None:
        """
        Initialize the FSCTv3 checker.

        Args:
            file (str): The name of the file to be checked.
            validate (bool): Whether to validate the file.
            compliance (str): The compliance standard to be used.
            sbom_spec (str): The SBOM specification to be used.
            maturity (int | str): The ordinal or the id of the highest
                maturity level to check.

        Raises:
            ValueError: If ``compliance`` is not ``fsct3``, ``sbom_spec`` is not
                supported, or ``maturity`` is not a level of the standard; the
                deprecated ``fsct3-min`` has only level 0.
        """
        standard = resolve_compliance_standard(compliance, stacklevel=2)
        if standard not in {"fsct3"}:
            raise ValueError("Only FSCTv3 Minimum Expected compliance is supported.")

        super().__init__(
            file=file,
            validate=validate,
            compliance=standard,
            sbom_spec=sbom_spec,
            maturity=resolve_maturity(compliance, maturity),
        )
