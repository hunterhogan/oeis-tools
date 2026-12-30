# SPDX-License-Identifier: MIT
# Organization: MathOpenTools
# Copyright (c) 2026 Hunter Hogan

"""Test the CSV files of triangles and diagonals."""

from __future__ import annotations

from pathlib import Path

import pytest

from oeis_tools.triangle_files import (
    read_diagonal,
    read_triangle,
    write_diagonal,
    write_triangle,
)

TRIANGLE = {5: (29,), 2: (11, 13), 3: (17, 19, 23)}


@pytest.fixture
def path(tmp_path: Path) -> Path:
    """Return the path of a file in a directory that does not exist."""
    return tmp_path / "nested" / "file.csv"


@pytest.mark.parametrize(
    ("append", "expected"),
    [
        (False, "2,11,13\n3,17,19,23\n5,29\n"),
        (True, "7,37\n2,11,13\n3,17,19,23\n5,29\n"),
    ],
)
def test_write_triangle(path: Path, append: bool, expected: str) -> None:
    """Sort the rows, and replace the file or add to it."""
    write_triangle({7: (37,)}, path)
    assert write_triangle(TRIANGLE, path, append=append) == path
    assert path.read_text(encoding="utf-8") == expected


@pytest.mark.parametrize("triangle", [{}, TRIANGLE, {0: (), 1: (2**100, -3)}])
def test_read_triangle(path: Path, triangle: dict[int, tuple[int]]) -> None:
    assert read_triangle(write_triangle(triangle, path)) == triangle


def test_read_triangle_malformed(tmp_path: Path) -> None:
    path = tmp_path / "file.csv"
    path.write_text("n,cells\n2,11\n", encoding="utf-8")
    with pytest.raises(ValueError, match="invalid literal"):
        read_triangle(path)


def test_diagonals(path: Path) -> None:
    """Keep several diagonals in one file."""
    write_diagonal({5: 2**100, 3: 11}, path, 2)
    write_diagonal({3: 7}, path, 1, append=True)
    assert path.read_text(encoding="utf-8") == (
        f"3,2,11\n5,2,{2**100}\n3,1,7\n"
    )
    assert read_diagonal(path, 1) == {3: 7}
    assert read_diagonal(path, 3) == {}
    write_diagonal({2: 5}, path, 2, append=True)
    assert list(read_diagonal(path, 2).items()) == [
        (2, 5),
        (3, 11),
        (5, 2**100),
    ]


@pytest.mark.parametrize(
    ("contents", "match"),
    [
        ("3,2,11\n3,2,13\n", "two values for row 3"),
        ("3,2\n", "expected three integers"),
        ("3,2,11,13\n", "expected three integers"),
    ],
)
def test_read_diagonal_malformed(
    tmp_path: Path, contents: str, match: str
) -> None:
    path = tmp_path / "file.csv"
    path.write_text(contents, encoding="utf-8")
    with pytest.raises(ValueError, match=match):
        read_diagonal(path, 2)
