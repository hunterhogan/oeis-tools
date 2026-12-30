# SPDX-License-Identifier: MIT
# Organization: MathOpenTools
# Copyright (c) 2026 Hunter Hogan

"""Test the local b-files."""

from __future__ import annotations

from pathlib import Path, PurePosixPath

import pytest

from oeis_tools.terms import (
    format_bfile,
    make_path_bfile,
    merge_terms,
    parse_bfile,
    read_terms,
    update_terms,
)

OEIS_ID = "A400429"


def write_bfile(contents: str, path_terms: Path) -> Path:
    """Write the b-file of the tests."""
    path = path_terms / "files" / "A400" / "b400429.txt"
    path.parent.mkdir(parents=True)
    path.write_text(contents, encoding="utf-8")
    return path


@pytest.mark.parametrize(
    ("contents", "expected"),
    [
        ("", {}),
        ("# A400429\n\n  # primes\n", {}),
        ("2 11\n3\t13\n  5   -17  \n", {2: 11, 3: 13, 5: -17}),
        ("-1 0 # origin\n0 19\n", {-1: 0, 0: 19}),
        (f"2 {2**100}\n", {2: 2**100}),
        ("2 11\r\n3 13\r\n", {2: 11, 3: 13}),
    ],
    ids=["empty", "comments", "spaces", "inline comment", "large", "crlf"],
)
def test_parse_bfile(contents: str, expected: dict[int, int]) -> None:
    assert parse_bfile(contents) == expected


@pytest.mark.parametrize(
    "contents", ["2 11\n3\n", "2 11\n<!DOCTYPE html>\n", "2 11\n3 # 13\n"]
)
def test_parse_bfile_malformed(contents: str) -> None:
    with pytest.raises(ValueError, match="b-file, line 2: expected 'n a"):
        parse_bfile(contents)


@pytest.mark.parametrize(
    ("terms", "expected"),
    [({}, ""), ({3: 13, -1: 0, 2: -11}, "-1 0\n2 -11\n3 13\n")],
)
def test_format_bfile(terms: dict[int, int], expected: str) -> None:
    assert format_bfile(terms) == expected


@pytest.mark.parametrize("oeis_id", ["A400429", " a400429 "])
def test_make_path_bfile(oeis_id: str) -> None:
    """Use the layout of oeisdata and the type of the given path."""
    path = make_path_bfile(oeis_id, PurePosixPath("data"))
    assert path == PurePosixPath("data/files/A400/b400429.txt")
    assert type(path) is PurePosixPath


@pytest.mark.parametrize("oeis_id", ["", "A45", "../../A400429"])
def test_make_path_bfile_invalid_id(oeis_id: str) -> None:
    with pytest.raises(ValueError, match="Invalid OEIS ID"):
        make_path_bfile(oeis_id, Path("data"))


def test_read_terms(tmp_path: Path) -> None:
    assert read_terms(OEIS_ID, tmp_path) == {}
    write_bfile("# primes\n2 11\n", tmp_path)
    assert read_terms(OEIS_ID, tmp_path) == {2: 11}


def test_merge_terms(tmp_path: Path) -> None:
    """Prefer the first directory; one without the b-file is fine."""
    write_bfile("2 11\n3 13\n", tmp_path / "first")
    write_bfile("3 701\n4 17\n", tmp_path / "second")
    paths = [tmp_path / name for name in ("first", "absent", "second")]
    assert merge_terms(OEIS_ID, paths) == {2: 11, 3: 13, 4: 17}


@pytest.mark.parametrize(
    ("contents", "terms", "expected"),
    [
        (None, {3: 13, 2: 11}, "2 11\n3 13\n"),
        (
            "# primes\n2 701\n5 709\n",
            {2: 719, 4: 727},
            "# primes\n2 701\n4 727\n5 709\n",
        ),
        ("5 709\n\n# primes\n2 701\n", {2: 719}, None),
        ("2 11\n  # primes", {3: 13}, "  # primes\n2 11\n3 13\n"),
    ],
    ids=["absent", "stored value stays", "nothing new", "comments first"],
)
def test_update_terms(
    tmp_path: Path,
    contents: str | None,
    terms: dict[int, int],
    expected: str | None,
) -> None:
    """Keep the stored terms, and write only if an index is new."""
    if contents is not None:
        write_bfile(contents, tmp_path)
    path = update_terms(OEIS_ID, terms, tmp_path)
    assert path == tmp_path / "files" / "A400" / "b400429.txt"
    assert path.read_text(encoding="utf-8") == (expected or contents)
    assert list(path.parent.iterdir()) == [path]


def test_update_terms_without_terms(tmp_path: Path) -> None:
    """Create nothing if there are no terms."""
    assert not update_terms(OEIS_ID, {}, tmp_path).exists()
    assert list(tmp_path.iterdir()) == []


def test_failed_write_keeps_the_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Never leave an incomplete b-file, or a temporary one."""
    path = write_bfile("2 11\n", tmp_path)

    def fail(source: object, destination: object) -> None:
        raise OSError("disk error")

    monkeypatch.setattr("oeis_tools._files.os.replace", fail)
    with pytest.raises(OSError, match="disk error"):
        update_terms(OEIS_ID, {3: 13}, tmp_path)
    assert path.read_text(encoding="utf-8") == "2 11\n"
    assert list(path.parent.iterdir()) == [path]
