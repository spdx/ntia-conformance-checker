# SPDX-FileCopyrightText: 2026-present SPDX contributors
# SPDX-FileType: SOURCE
# SPDX-License-Identifier: Apache-2.0

"""Tests that slow tests run only with ``--slow``."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest_plugins = ["pytester"]


@pytest.mark.parametrize(
    ("args", "outcome"),
    [([], {"passed": 1, "skipped": 1}), (["--slow"], {"passed": 2})],
    ids=["default", "asked for"],
)
def test_slow_tests_are_skipped_by_default(
    pytester: pytest.Pytester, args: list[str], outcome: dict[str, int]
) -> None:
    """A test marked ``slow`` is skipped unless ``--slow`` is given."""
    pytester.makeconftest((Path(__file__).parent / "conftest.py").read_text("utf-8"))
    pytester.makepyfile("""
        import pytest

        def test_fast():
            pass

        @pytest.mark.slow
        def test_slow():
            pass
        """)
    pytester.runpytest(*args).assert_outcomes(**outcome)
