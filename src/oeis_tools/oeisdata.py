# SPDX-License-Identifier: MIT
# Organization: MathOpenTools
# Copyright (c) 2026 Hunter Hogan

"""Read sequences from a local copy of the oeisdata repository.

The OEIS publishes its data in https://github.com/oeis/oeisdata. The
entry of A000682 is `seq/A000/A000682.seq`, and its b-file is
`files/A000/b000682.txt`. These functions read a clone of it, or any
directory with the same layout. They do not use the network; to get the
files, see `oeis_tools.oeisdata_clone`.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, TypeVar

from ._files import write_text
from .terms import format_bfile, make_path_bfile, read_optional, read_terms
from .utils import normalize_oeis_id

if TYPE_CHECKING:
    from collections.abc import Iterable
    from pathlib import Path, PurePath

    AnyPath = TypeVar("AnyPath", bound=PurePath)


def make_path_entry(oeis_id: str, path: AnyPath) -> AnyPath:
    """Locate the entry of a sequence, a `.seq` file.

    Parameters
    ----------
    oeis_id : str
        OEIS ID, ignoring case and outer spaces.
    path : PurePath
        Root of the directory. The result has the same type.

    Returns
    -------
    path_entry : PurePath
        For example, `path / "seq/A000/A000682.seq"`. The file may not
        exist.

    Raises
    ------
    ValueError
        If the ID is invalid.
    """
    oeis_id = normalize_oeis_id(oeis_id)
    return path / "seq" / oeis_id[:4] / f"{oeis_id}.seq"


def find_missing_entries(
    oeis_ids: Iterable[str], path_oeisdata: Path
) -> list[str]:
    """Select the sequences that have no entry in a directory.

    Parameters
    ----------
    oeis_ids : Iterable[str]
        OEIS IDs, ignoring case and outer spaces.
    path_oeisdata : Path
        Directory with the layout of oeisdata.

    Returns
    -------
    missing : list[str]
        IDs without a `.seq` file, in the order given.
    """
    return [
        oeis_id
        for oeis_id in map(normalize_oeis_id, oeis_ids)
        if not make_path_entry(oeis_id, path_oeisdata).exists()
    ]


def parse_entry(entry: str, tags: str) -> list[str]:
    """Select the lines of an entry by their tags.

    Parameters
    ----------
    entry : str
        Contents of a `.seq` file, with lines such as
        `%S A000682 1,1,2,4,10,24`.
    tags : str
        One or more letters: "N" for the name, "STU" for the terms.
        See https://oeis.org/eishelp1.html.

    Returns
    -------
    lines : list[str]
        Text after the ID of each selected line, in the order of the
        entry.
    """
    return re.findall(
        rf"^%[{re.escape(tags)}] A\d+ (.*)$", entry, re.MULTILINE
    )


def parse_offset(entry: str) -> int:
    """Read the index of the first term, in the `%O` line of an entry.

    Parameters
    ----------
    entry : str
        Contents of a `.seq` file.

    Returns
    -------
    offset : int
        First number of the `%O` line.

    Raises
    ------
    ValueError
        If the entry has no `%O` line.
    """
    lines = parse_entry(entry, "O")
    if not lines:
        raise ValueError("The entry has no %O line with the offset")
    return int(lines[0].partition(",")[0])


def parse_entry_terms(entry: str) -> dict[int, int]:
    """Read the terms in the `%S`, `%T` and `%U` lines of an entry.

    Parameters
    ----------
    entry : str
        Contents of a `.seq` file.

    Returns
    -------
    terms : dict[int, int]
        Terms by index, starting at the offset.

    Raises
    ------
    ValueError
        As in `parse_offset`.
    """
    values = ",".join(parse_entry(entry, "STU")).split(",")
    return dict(
        enumerate(map(int, filter(str.strip, values)), parse_offset(entry))
    )


def read_terms_published(oeis_id: str, path_oeisdata: Path) -> dict[int, int]:
    """Read the published terms of a sequence.

    Many sequences have no uploaded b-file. Their terms come from the
    entry.

    Parameters
    ----------
    oeis_id : str
        OEIS ID, ignoring case and outer spaces.
    path_oeisdata : Path
        Directory with the layout of oeisdata.

    Returns
    -------
    terms : dict[int, int]
        Terms by index.

    Raises
    ------
    FileNotFoundError
        If there is neither a b-file nor an entry.
    ValueError
        If the ID is invalid or a file is malformed.
    """
    return read_terms(oeis_id, path_oeisdata) or parse_entry_terms(
        make_path_entry(oeis_id, path_oeisdata).read_text(encoding="utf-8")
    )


def remove_terms_published(
    oeis_id: str, path_oeisdata: Path, path_terms: Path
) -> Path:
    """Remove from your own b-file the terms that the OEIS now has.

    A term is removed only if its value is the published one. If the
    values differ, yours stays, so that you can compare them. A b-file
    with nothing left is deleted.

    Parameters
    ----------
    oeis_id : str
        OEIS ID, ignoring case and outer spaces.
    path_oeisdata : Path
        Directory with the published files.
    path_terms : Path
        Directory with your own b-files.

    Returns
    -------
    path_bfile : Path
        Your b-file, which may no longer exist.

    Raises
    ------
    FileNotFoundError, ValueError
        As in `read_terms_published`.
    """
    path_bfile = make_path_bfile(oeis_id, path_terms)
    published = set(
        format_bfile(read_terms_published(oeis_id, path_oeisdata)).splitlines()
    )
    contents = read_optional(path_bfile)
    remaining = "".join(
        line
        for line in contents.splitlines(keepends=True)
        if line.rstrip("\n") not in published
    )
    if not remaining:
        path_bfile.unlink(missing_ok=True)
    elif remaining != contents:
        write_text(remaining, path_bfile)
    return path_bfile
