"""Tests for validating the checker against real-world SBOMs.

The SBOM samples used in these tests are extracted from the "Wild SBOMs:
a Large-scale Dataset of Software Bills of Materials from Public Code" dataset.
Source: https://zenodo.org/records/17397281 (arXiv:2503.15021)
Data license: CC0-1.0
"""

import os
from typing import Any

import pytest

from ntia_conformance_checker import SbomChecker

DATA_DIR = os.path.join(os.path.dirname(__file__), "data", "real_world_sboms")

# Files that take more than a minute to parse; run them with ``--slow``.
SLOW_FILES = {"spdx_sample_04.spdx"}


def get_sbom_files() -> list[Any]:
    """
    Returns a list of all files in tests/data/real_world
    so pytest can generate a test case for each one.
    """
    if not os.path.exists(DATA_DIR):
        return []

    files = [
        f for f in os.listdir(DATA_DIR) if os.path.isfile(os.path.join(DATA_DIR, f))
    ]

    return [
        pytest.param(f, marks=pytest.mark.slow) if f in SLOW_FILES else f
        for f in files
        if not f.startswith(".")
    ]


@pytest.mark.parametrize("filename", get_sbom_files())
def test_real_world_robustness(filename: str) -> None:
    """
    Test that the checker does not CRASH on real-world inputs.
    We do not expect these to be compliant; we just want no unhandled exceptions.
    """
    filepath = os.path.join(DATA_DIR, filename)
    print(f"\nTesting file: {filename}")

    try:
        sbom = SbomChecker(filepath)
        is_compliant = sbom.compliant
        assert isinstance(is_compliant, bool)

    except Exception as e:  # pylint: disable=broad-exception-caught
        # If it crashes, fail the test and show us the error
        pytest.fail(f"CRASHED on {filename} with error: {e}")
