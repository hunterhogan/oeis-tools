# SPDX-License-Identifier: MIT
# Organization: MathOpenTools
# Copyright (c) 2026 Hunter Hogan

"""Test the reading of the files of oeisdata."""

from __future__ import annotations

from pathlib import Path

import pytest

from oeis_tools.oeisdata import (
    find_missing_entries,
    make_path_entry,
    parse_entry,
    parse_entry_terms,
    parse_offset,
    read_terms_published,
    remove_terms_published,
)
from oeis_tools.terms import make_path_bfile

OEIS_ID = "A400429"
ENTRY = "%S A400429 11,13\n%O A400429 2,1\n"


def write(contents: str, path: Path) -> Path:
    """Write a file and its directories."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(contents, encoding="utf-8")
    return path


@pytest.mark.parametrize(
    ("entry", "tags", "expected"),
    [
        (
            "%S A400429 11,13,\n%T A400429 17\n%C A400429 %S\n",
            "ST",
            ["11,13,", "17"],
        ),
        ("%I A400429 #7\n%N A400429 A %N 2.\n", "N", ["A %N 2."]),
        ("%S A400429 11,13\n", "U", []),
    ],
    ids=["two tags", "tag in the text", "absent"],
)
def test_parse_entry(entry: str, tags: str, expected: list[str]) -> None:
    assert parse_entry(entry, tags) == expected


@pytest.mark.parametrize(
    ("entry", "expected"),
    [
        (ENTRY, {2: 11, 3: 13}),
        (
            "%S A400429 11,\n%T A400429 -13,\n%U A400429 0\n%O A400429 -1,2\n",
            {-1: 11, 0: -13, 1: 0},
        ),
        ("%S A400429\n%O A400429 1,1\n", {}),
    ],
    ids=["one line", "three lines", "no terms"],
)
def test_parse_entry_terms(entry: str, expected: dict[int, int]) -> None:
    """Join the lines, and number the terms from the offset."""
    assert parse_entry_terms(entry) == expected


def test_parse_offset() -> None:
    assert parse_offset("%O A400429 -1,2\n") == -1
    with pytest.raises(ValueError, match="no %O line"):
        parse_offset("%S A400429 11,13\n")


def test_find_missing_entries(tmp_path: Path) -> None:
    path = write(ENTRY, make_path_entry(" a400429", tmp_path))
    assert path == tmp_path / "seq" / "A400" / "A400429.seq"
    ids = ["a000682", OEIS_ID, "A000045"]
    assert find_missing_entries(ids, tmp_path) == ["A000682", "A000045"]


def test_read_terms_published(tmp_path: Path) -> None:
    """Prefer the b-file; without one, use the entry."""
    with pytest.raises(FileNotFoundError):
        read_terms_published(OEIS_ID, tmp_path)
    write(ENTRY, make_path_entry(OEIS_ID, tmp_path))
    assert read_terms_published(OEIS_ID, tmp_path) == {2: 11, 3: 13}
    write("2 11\n3 13\n4 17\n", make_path_bfile(OEIS_ID, tmp_path))
    assert read_terms_published(OEIS_ID, tmp_path) == {2: 11, 3: 13, 4: 17}


@pytest.mark.parametrize(
    ("contents", "expected"),
    [
        ("# primes\n2 11\n4 17\n", "# primes\n4 17\n"),
        ("2 11\n3 719\n", "3 719\n"),
        ("4 17\n", "4 17\n"),
        ("2 11\n", None),
        (None, None),
    ],
    ids=["published", "other value", "unpublished", "all", "absent"],
)
def test_remove_terms_published(
    tmp_path: Path, contents: str | None, expected: str | None
) -> None:
    """Remove a term if its value is the published one."""
    write(ENTRY, make_path_entry(OEIS_ID, tmp_path / "oeisdata"))
    if contents is not None:
        write(contents, make_path_bfile(OEIS_ID, tmp_path / "terms"))
    path = remove_terms_published(
        OEIS_ID, tmp_path / "oeisdata", tmp_path / "terms"
    )
    assert path == make_path_bfile(OEIS_ID, tmp_path / "terms")
    if expected is None:
        assert not path.exists()
    else:
        assert path.read_text(encoding="utf-8") == expected
