# SPDX-License-Identifier: MIT
# Organization: MathOpenTools
# Copyright (c) 2026 Hunter Hogan

"""Save triangles and diagonals as CSV files, and read them back.

The files are UTF-8, without a header. A row of a triangle is its number
followed by its cells; a line of a diagonal has the row number, the
number of the diagonal and the value.
"""

from __future__ import annotations

import csv
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator, Mapping, Sequence
    from pathlib import Path


def _write_csv(
    records: Iterable[Iterable[int]], path: Path, append: bool
) -> Path:
    """Write the records, creating the missing directories."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a" if append else "w", encoding="utf-8", newline="") as f:
        csv.writer(f).writerows(records)
    return path


def _iterate_csv(path: Path) -> Iterator[tuple[int, ...]]:
    """Yield the integers of each line that is not empty."""
    with path.open(encoding="utf-8", newline="") as f:
        for record in filter(None, csv.reader(f)):
            yield tuple(map(int, record))


def write_triangle(
    triangle: Mapping[int, Sequence[int]], path: Path, append: bool = False
) -> Path:
    """Save the rows of a triangle, in ascending order.

    Parameters
    ----------
    triangle : Mapping[int, Sequence[int]]
        Cells of each row, by row number.
    path : Path
        CSV file. Its missing directories are created.
    append : bool
        Add the rows to the file instead of replacing it.

    Returns
    -------
    path : Path
        The supplied path.
    """
    return _write_csv(
        ((n, *triangle[n]) for n in sorted(triangle)), path, append
    )


def read_triangle(path: Path) -> dict[int, tuple[int, ...]]:
    """Read a triangle saved by `write_triangle`.

    Parameters
    ----------
    path : Path
        CSV file.

    Returns
    -------
    triangle : dict[int, tuple[int, ...]]
        Cells of each row, in the order of the file. If a row number is
        repeated, the last one counts.

    Raises
    ------
    ValueError
        If a field is not an integer.
    """
    return {n: tuple(cells) for n, *cells in _iterate_csv(path)}


def write_diagonal(
    diagonal: Mapping[int, int],
    path: Path,
    diagonal_index: int,
    append: bool = False,
) -> Path:
    """Save a diagonal, in ascending order of the rows.

    One file can hold several diagonals: write them with `append`.

    Parameters
    ----------
    diagonal : Mapping[int, int]
        Values by row number, as `get_triangle_diagonal` returns them.
    path : Path
        CSV file. Its missing directories are created.
    diagonal_index : int
        Number of the diagonal.
    append : bool
        Add the lines to the file instead of replacing it.

    Returns
    -------
    path : Path
        The supplied path.
    """
    return _write_csv(
        ((n, diagonal_index, diagonal[n]) for n in sorted(diagonal)),
        path,
        append,
    )


def read_diagonal(path: Path, diagonal_index: int) -> dict[int, int]:
    """Read one of the diagonals saved by `write_diagonal`.

    Parameters
    ----------
    path : Path
        CSV file.
    diagonal_index : int
        Number of the diagonal.

    Returns
    -------
    diagonal : dict[int, int]
        Values by row number, in ascending order; empty if the file does
        not have the diagonal.

    Raises
    ------
    ValueError
        If a line does not have three integers, or the diagonal has two
        values for one row.
    """
    diagonal: dict[int, int] = {}
    for record in _iterate_csv(path):
        if len(record) != 3:
            raise ValueError(
                f"{path}: expected three integers (row, diagonal, value), "
                f"got {record}"
            )
        n, index, value = record
        if index != diagonal_index:
            continue
        if n in diagonal:
            raise ValueError(
                f"{path}: diagonal {diagonal_index} has two values for row {n}"
            )
        diagonal[n] = value
    return dict(sorted(diagonal.items()))
