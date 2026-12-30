# SPDX-License-Identifier: MIT
# Organization: MathOpenTools
# Copyright (c) 2026 Hunter Hogan

r"""Read and write b-files in a local directory.

A directory of terms has the layout of the oeisdata repository
(https://github.com/oeis/oeisdata): the b-file of A000682 is
`files/A000/b000682.txt`. Use it for the terms that you compute and the
OEIS does not have yet. Nothing here uses the network.

    >>> from oeis_tools.terms import format_bfile, parse_bfile
    >>> parse_bfile("# Primes\n1 2\n2 3\n")
    {1: 2, 2: 3}
    >>> format_bfile({2: 3, 1: 2})
    '1 2\n2 3\n'
"""

from __future__ import annotations

from typing import TYPE_CHECKING, TypeVar

from ._files import write_text
from .utils import normalize_oeis_id, oeis_bfile

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator, Mapping
    from pathlib import Path, PurePath

    AnyPath = TypeVar("AnyPath", bound=PurePath)


def iterate_records(
    contents: str, name: str = "b-file"
) -> Iterator[tuple[int, int]]:
    """Yield the index and the value of each line of a b-file.

    Empty lines, and the text of a line after `#`, are ignored.

    Parameters
    ----------
    contents : str
        Contents of the b-file.
    name : str
        Name of the b-file in the error message.

    Yields
    ------
    record : tuple[int, int]
        `(n, a(n))`, in the order of the file.

    Raises
    ------
    ValueError
        If a line is not "n a(n)".
    """
    for number, line in enumerate(contents.splitlines(), 1):
        fields = line.partition("#")[0].split()
        if not fields:
            continue
        try:
            index, value, *_ = fields
            record = int(index), int(value)
        except ValueError:
            raise ValueError(
                f"{name}, line {number}: "
                f"expected 'n a(n)', got {line.strip()[:60]!r}"
            ) from None
        yield record


def parse_bfile(contents: str) -> dict[int, int]:
    """Read the terms in the text of a b-file.

    Parameters
    ----------
    contents : str
        Contents of the b-file.

    Returns
    -------
    terms : dict[int, int]
        Terms by index, in the order of the file.

    Raises
    ------
    ValueError
        If a line is not "n a(n)".
    """
    return dict(iterate_records(contents))


def format_bfile(terms: Mapping[int, int]) -> str:
    """Write terms as the text of a b-file.

    Parameters
    ----------
    terms : Mapping[int, int]
        Terms by index, in any order. Gaps are allowed.

    Returns
    -------
    contents : str
        One line "n a(n)" for each term, in ascending order of n.
    """
    return "".join(f"{n} {terms[n]}\n" for n in sorted(terms))


def make_path_bfile(oeis_id: str, path: AnyPath) -> AnyPath:
    """Locate a b-file in a directory with the layout of oeisdata.

    Parameters
    ----------
    oeis_id : str
        OEIS ID, ignoring case and outer spaces.
    path : PurePath
        Root of the directory. The result has the same type.

    Returns
    -------
    path_bfile : PurePath
        For example, `path / "files/A000/b000682.txt"`. The file may
        not exist.

    Raises
    ------
    ValueError
        If the ID is invalid.
    """
    oeis_id = normalize_oeis_id(oeis_id)
    return path / "files" / oeis_id[:4] / oeis_bfile(oeis_id)


def read_optional(path: Path) -> str:
    """Return the UTF-8 text of a file, or "" if it does not exist."""
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return ""


def read_terms(oeis_id: str, path_terms: Path) -> dict[int, int]:
    """Read the local b-file of a sequence.

    Parameters
    ----------
    oeis_id : str
        OEIS ID, ignoring case and outer spaces.
    path_terms : Path
        Directory of terms, with the layout of oeisdata.

    Returns
    -------
    terms : dict[int, int]
        Terms by index; empty if there is no b-file.

    Raises
    ------
    ValueError
        If the ID is invalid or a line is not "n a(n)".
    """
    return parse_bfile(read_optional(make_path_bfile(oeis_id, path_terms)))


def merge_terms(oeis_id: str, paths_terms: Iterable[Path]) -> dict[int, int]:
    """Read the terms of a sequence from several directories.

    Parameters
    ----------
    oeis_id : str
        OEIS ID, ignoring case and outer spaces.
    paths_terms : Iterable[Path]
        Directories of terms. If two of them have a value for the same
        index, the first one counts.

    Returns
    -------
    terms : dict[int, int]
        Terms by index.

    Raises
    ------
    ValueError
        As in `read_terms`.
    """
    terms: dict[int, int] = {}
    for path_terms in paths_terms:
        terms = {**read_terms(oeis_id, path_terms), **terms}
    return terms


def update_terms(
    oeis_id: str, terms: Mapping[int, int], path_terms: Path
) -> Path:
    """Add terms to the local b-file of a sequence.

    A term that is already in the file keeps its value. The file is
    written only if there is a new index: first its comment lines, then
    all the terms in ascending order.

    Parameters
    ----------
    oeis_id : str
        OEIS ID, ignoring case and outer spaces.
    terms : Mapping[int, int]
        Terms to add, by index.
    path_terms : Path
        Directory of terms, with the layout of oeisdata. It is created
        if needed.

    Returns
    -------
    path_bfile : Path
        The b-file. It does not exist if there was nothing to write.

    Raises
    ------
    ValueError
        As in `read_terms`.
    """
    path_bfile = make_path_bfile(oeis_id, path_terms)
    contents = read_optional(path_bfile)
    stored = parse_bfile(contents)
    if terms.keys() - stored.keys():
        comments = "".join(
            f"{line}\n"
            for line in contents.splitlines()
            if line.lstrip().startswith("#")
        )
        write_text(comments + format_bfile({**terms, **stored}), path_bfile)
    return path_bfile
