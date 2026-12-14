"""The packaged inventory counts for documents and effective levels."""

from __future__ import annotations

from parserV2.rule_inventory import (
    EXPECTED_DOCUMENT_COUNT,
    EXPECTED_LEVEL_COUNT,
    packaged_levels,
)


def test_packaged_rule_and_level_counts() -> None:
    levels = packaged_levels()

    assert len({key for key, _level in levels}) == EXPECTED_DOCUMENT_COUNT
    assert len(levels) == EXPECTED_LEVEL_COUNT
    assert len(set(levels)) == EXPECTED_LEVEL_COUNT
