# SPDX-FileCopyrightText: 2026 SPDX contributors
# SPDX-FileType: SOURCE
# SPDX-License-Identifier: Apache-2.0

"""SPDX 2.x specific data extraction adapter."""

from spdx_tools.spdx.model.document import Document
from spdx_tools.spdx.model.package import Package
from spdx_tools.spdx.model.spdx_no_assertion import SpdxNoAssertion
from spdx_tools.spdx.validation.validation_message import ValidationMessage

from .adapter_interface import SbomAdapter, is_blank_string

# SPDX 2.3.1 Annex F "External repository identifiers": referenceType values
_REFERENCE_TYPES: dict[str, str] = {
    "purl": "purl",
    "cpe22Type": "cpe22",
    "cpe23Type": "cpe23",
    "swid": "swid",
    "swh": "swhid",
    "gitoid": "gitoid",
}


def _is_blank(value: object, noassertion: bool = False) -> bool:
    """
    Check whether an SPDX 2 field value should be treated as blank.

    Blank means ``None``, ``SpdxNoAssertion``, or a blank string per
    :func:`is_blank_string`. spdx-tools keeps some keywords as plain strings,
    e.g. lowercase ``noassertion`` in ``copyrightText``.

    Args:
        value: The field value to check.
        noassertion: Whether ``NOASSERTION`` strings count as blank.

    Returns:
        bool: True if the value is considered blank.
    """
    if value is None or isinstance(value, SpdxNoAssertion):
        return True
    return is_blank_string(value, noassertion)


def _identifier_types(package: Package) -> set[str]:
    """
    Get the types of identifier a package has a value for.

    External references are SPDX 2.3.1 §7.21 "External reference field".
    """
    types = {
        _REFERENCE_TYPES[ref.reference_type]
        for ref in package.external_references
        if ref.reference_type in _REFERENCE_TYPES and not _is_blank(ref.locator)
    }
    if not _is_blank(package.spdx_id):
        types.add("spdxid")
    return types


class Spdx2Adapter(SbomAdapter):
    """Adapter for extracting data from SPDX 2.x documents."""

    def __init__(self, doc: Document) -> None:
        self.doc = doc

    def get_doc_spec_version(self) -> str | None:
        doc_creation_info = getattr(self.doc, "creation_info", None)
        if doc_creation_info:
            return getattr(doc_creation_info, "spdx_version", None)
        return None

    def check_author(self) -> bool:
        # Note that the spdx-tools's parser will raise an SPDXParsingError
        # anyway, if the document does not contain a creator.
        # So in practice, this section should always return True
        doc_creation_info = getattr(self.doc, "creation_info", None)
        if doc_creation_info:
            return bool(getattr(doc_creation_info, "creators", []))
        return False

    def check_timestamp(self) -> bool:
        # Note that the spdx-tools's parser will raise an SPDXParsingError,
        # if the document does not contain a timestamp.
        # So in practice, this section should always return True.
        doc_creation_info = getattr(self.doc, "creation_info", None)
        if doc_creation_info:
            return bool(getattr(doc_creation_info, "created", None))
        return False

    def get_sbom_name(self) -> str:
        doc_creation_info = getattr(self.doc, "creation_info", None)
        if doc_creation_info:
            return getattr(doc_creation_info, "name", "")
        return ""

    def get_components_without_names(
        self, reachable_ids: set[str]
    ) -> list[tuple[str, str]]:
        return [
            (package.name or "", package.spdx_id or "")
            for package in getattr(self.doc, "packages", [])
            if package.spdx_id in reachable_ids and _is_blank(package.name)
        ]

    def get_components_without_versions(
        self, reachable_ids: set[str]
    ) -> list[tuple[str, str]]:
        return [
            (package.name or "", package.spdx_id or "")
            for package in getattr(self.doc, "packages", [])
            if package.spdx_id in reachable_ids and _is_blank(package.version)
        ]

    def get_components_without_suppliers(
        self, reachable_ids: set[str]
    ) -> list[tuple[str, str]]:
        return [
            (package.name or "", package.spdx_id or "")
            for package in getattr(self.doc, "packages", [])
            if package.spdx_id in reachable_ids
            and _is_blank(package.supplier, noassertion=True)
        ]

    def get_components_without_identifiers(
        self, reachable_ids: set[str], id_types: frozenset[str] | None = None
    ) -> list[tuple[str, str]]:
        packages: list[Package] = getattr(self.doc, "packages", [])
        if id_types is None:
            return [
                (package.name or "", package.spdx_id or "")
                for package in packages
                if _is_blank(package.spdx_id)
            ]
        return [
            (package.name or "", package.spdx_id or "")
            for package in packages
            if package.spdx_id in reachable_ids
            and not id_types & _identifier_types(package)
        ]

    def get_components_without_concluded_licenses(
        self, reachable_ids: set[str]
    ) -> list[tuple[str, str]]:
        # Note: concluded license is mandatory in SPDX-2.2 and SPDX-2.3
        return [
            (package.name or "", package.spdx_id or "")
            for package in getattr(self.doc, "packages", [])
            if package.spdx_id in reachable_ids
            and _is_blank(package.license_concluded, noassertion=True)
        ]

    def get_components_without_copyright_texts(
        self, reachable_ids: set[str]
    ) -> list[tuple[str, str]]:
        return [
            (package.name or "", package.spdx_id or "")
            for package in getattr(self.doc, "packages", [])
            if package.spdx_id in reachable_ids
            and _is_blank(package.copyright_text, noassertion=True)
        ]

    def get_total_number_components(self) -> int:
        """In SPDX 2, this returns the total count of packages."""
        return len(getattr(self.doc, "packages", []))

    def get_sbom_types(
        self, conformance_messages: list[ValidationMessage]
    ) -> list[str]:
        # SBOM type is only available in SPDX 3
        return []
