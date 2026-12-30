# SPDX-License-Identifier: MIT
# Organization: MathOpenTools
# Copyright (c) 2026 Hunter Hogan

"""Get the files of sequences from a local clone of oeisdata.

https://github.com/oeis/oeisdata has more than 687,000 files, so the
useful clone is partial and sparse: it knows the names of all the files,
but has the contents of only the sequences that you ask for. Make it
once, with Git:

    git clone --filter=blob:none --sparse https://github.com/oeis/oeisdata

Then `update_oeisdata` does all the work: it pulls the clone, adds the
sequences that it lacks, and copies their files to a directory of yours,
which `oeis_tools.oeisdata` can read.

This module needs dulwich and tqdm:

    pip install "oeis-tools[oeisdata]"

It does not need the `git` command. It changes the clone only with
operations of dulwich, and avoids the ones that read every file.
"""

from __future__ import annotations

from functools import partial
from io import RawIOBase
from pathlib import PurePosixPath
from typing import TYPE_CHECKING, Any

from ._files import write_bytes
from .oeisdata import (
    find_missing_entries,
    make_path_entry,
    remove_terms_published,
)
from .terms import make_path_bfile
from .utils import normalize_oeis_id

try:
    from dulwich import client, diff_tree, index, objectspec, porcelain
    from dulwich.repo import MemoryRepo, Repo
    from tqdm.auto import tqdm
except ImportError as exc:
    raise ImportError(
        "dulwich and tqdm are required for the clone of oeisdata. "
        'Install with: pip install "oeis-tools[oeisdata]"'
    ) from exc

if TYPE_CHECKING:
    from collections.abc import Iterable
    from pathlib import Path

    from dulwich.objects import ObjectID


class _StreamStatus(RawIOBase):
    """Show the messages of dulwich in a status bar."""

    def __init__(self, status_bar: tqdm) -> None:
        super().__init__()
        self.status_bar = status_bar

    def write(self, message: Any, /) -> int:
        """Show the message and return its number of bytes."""
        contents = bytes(message)
        _show_message(self.status_bar, contents)
        return len(contents)


def _make_status_bar(description: str) -> tqdm:
    """Show an operation of unknown length: time and last message."""
    return tqdm(
        desc=description, leave=False, bar_format="{desc} {elapsed}{postfix}"
    )


def _show_message(status_bar: tqdm, message: bytes) -> None:
    status_bar.set_postfix_str(message.decode(errors="replace").strip())


def _make_paths(
    oeis_ids: Iterable[str], root: PurePosixPath
) -> list[PurePosixPath]:
    """Return the paths of the entry and the b-file of each sequence."""
    return [
        make_path(oeis_id, root)
        for oeis_id in oeis_ids
        for make_path in (make_path_entry, make_path_bfile)
    ]


def _fetch_blobs(
    repository: Repo, blob_ids: Iterable[ObjectID], status_bar: tqdm
) -> None:
    """Add to the partial clone the contents that it lacks.

    A fetch into the clone would not work: the clone says that it has
    the commits, so the server does not send their files. The fetch goes
    to a repository in memory, and the files are copied from it.
    """
    missing = [
        blob_id
        for blob_id in blob_ids
        if blob_id not in repository.object_store
    ]
    if not missing:
        return

    def determine_wants(refs: Any, depth: int | None = None) -> list[ObjectID]:
        return missing

    memory = MemoryRepo()
    _, url = porcelain.get_remote_repo(repository)
    git_client, path = client.get_transport_and_path(url)
    git_client.fetch(
        path,
        memory,
        determine_wants=determine_wants,
        progress=partial(_show_message, status_bar),
    )
    repository.object_store.add_objects(
        [(memory.object_store[blob_id], None) for blob_id in missing]
    )


def add_sparse_checkout(oeis_ids: Iterable[str], path_clone: Path) -> Path:
    """Add to the clone the files of the sequences that it lacks.

    It adds the entry and the b-file of each missing sequence to the
    sparse checkout, downloads them and writes them. If the clone has
    all the entries, it changes nothing and does not use the network.

    `dulwich.porcelain.sparse_checkout` would compare each pattern with
    each of the paths, which takes more than an hour.

    Parameters
    ----------
    oeis_ids : Iterable[str]
        OEIS IDs, ignoring case and outer spaces.
    path_clone : Path
        Local clone of oeisdata, with a sparse checkout.

    Returns
    -------
    path_clone : Path
        The supplied path.
    """
    missing = find_missing_entries(oeis_ids, path_clone)
    if not missing:
        return path_clone
    with (
        Repo(str(path_clone)) as repository,
        _make_status_bar("Add files to the oeisdata clone") as status_bar,
    ):
        worktree = repository.get_worktree()
        patterns = worktree.get_sparse_checkout_patterns()
        added = map(str, _make_paths(missing, PurePosixPath("/")))
        worktree.set_sparse_checkout_patterns(
            list(dict.fromkeys([*patterns, *added]))
        )
        tree_id = objectspec.parse_commit(repository, b"HEAD").tree
        changes = list(
            diff_tree.tree_changes(
                repository.object_store,
                None,
                tree_id,
                paths=[
                    str(path).encode()
                    for path in _make_paths(missing, PurePosixPath())
                ],
            )
        )
        if changes:
            _fetch_blobs(
                repository, [change.new.sha for change in changes], status_bar
            )
            index.update_working_tree(
                repository,
                None,
                tree_id,
                iter(changes),
                blob_normalizer=repository.get_blob_normalizer(
                    config=repository.get_config_stack(), tree=tree_id
                ),
            )
    return path_clone


def pull_oeisdata(path_clone: Path) -> Path:
    """Pull the clone, without the garbage collection of dulwich.

    At the end of a pull, the garbage collection would repack the
    partial clone object by object, and seem to hang.

    Parameters
    ----------
    path_clone : Path
        Local clone of oeisdata.

    Returns
    -------
    path_clone : Path
        The supplied path.
    """
    with (
        Repo(str(path_clone)) as repository,
        _make_status_bar("Pull oeisdata") as status_bar,
    ):
        # `pull` has no parameter to prevent the garbage collection.
        repository._autogc_disabled = True
        porcelain.pull(repository, errstream=_StreamStatus(status_bar))
    return path_clone


def copy_oeisdata(
    oeis_ids: Iterable[str], path_clone: Path, path_oeisdata: Path
) -> Path:
    """Copy the files of some sequences from the clone, without a pull.

    The sequences that the clone lacks are added to it first.

    Parameters
    ----------
    oeis_ids : Iterable[str]
        OEIS IDs, ignoring case and outer spaces.
    path_clone : Path
        Local clone of oeisdata.
    path_oeisdata : Path
        Directory that receives the files, in the same layout.

    Returns
    -------
    path_oeisdata : Path
        The supplied path.
    """
    oeis_ids = list(oeis_ids)
    add_sparse_checkout(oeis_ids, path_clone)
    for relative_path in _make_paths(oeis_ids, PurePosixPath()):
        source = path_clone / relative_path
        if source.exists():  # many sequences have no b-file
            write_bytes(source.read_bytes(), path_oeisdata / relative_path)
    return path_oeisdata


def _remove_empty_directories(path_terms: Path) -> None:
    """Remove the empty directories such as `files/A000`."""
    for directory in path_terms.glob("files/*/"):
        if directory.is_dir() and not any(directory.iterdir()):
            directory.rmdir()


def update_oeisdata(
    oeis_ids: Iterable[str],
    path_clone: Path,
    path_oeisdata: Path,
    path_terms: Path | None = None,
) -> Path:
    """Get the newest published files of some sequences.

    It pulls the clone, copies the files of the sequences and, if you
    keep your own terms, removes from them the ones that are now
    published.

    Parameters
    ----------
    oeis_ids : Iterable[str]
        OEIS IDs, ignoring case and outer spaces.
    path_clone : Path
        Local clone of oeisdata.
    path_oeisdata : Path
        Directory that receives the files, in the same layout.
    path_terms : Path or None
        Directory of your own b-files, as in `oeis_tools.terms`. By
        default, none.

    Returns
    -------
    path_oeisdata : Path
        The supplied path.

    See Also
    --------
    `oeis_tools.oeisdata.read_terms_published`
        Read the terms of the copied files.
    """
    oeis_ids = list(oeis_ids)
    copy_oeisdata(oeis_ids, pull_oeisdata(path_clone), path_oeisdata)
    if path_terms is not None:
        missing = set(find_missing_entries(oeis_ids, path_oeisdata))
        for oeis_id in tqdm(
            oeis_ids, desc="Remove published terms", leave=False
        ):
            if normalize_oeis_id(oeis_id) not in missing:
                remove_terms_published(oeis_id, path_oeisdata, path_terms)
        _remove_empty_directories(path_terms)
    return path_oeisdata
