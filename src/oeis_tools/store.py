# SPDX-License-Identifier: MIT
# Organization: MathOpenTools
# Copyright (c) 2026 Hunter Hogan

"""Keep b-files of the OEIS on disk, to read them without a download.

The store is off until you call `use_store`, so nothing is written to
disk unless you ask. While it is on, `BFile`, `Sequence.bfile` and the
triangle functions read the stored b-files first, and download and store
the missing ones.

Each b-file is kept as published, next to a small JSON file with its
dates and its ETag. The directory has the layout of the oeisdata
repository: `files/A000/b000045.txt`. The terms that you compute do not
belong here; keep them in another directory, with `oeis_tools.terms`.

    >>> from oeis_tools import BFile, use_store
    >>> path = use_store("a/directory")  # doctest: +SKIP
    >>> BFile("A000045").data[:5]  # doctest: +SKIP
    [0, 1, 1, 2, 3]
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any

import requests

from ._files import write_bytes, write_text
from .terms import iterate_records, make_path_bfile
from .utils import normalize_oeis_id, oeis_bfile, oeis_url

if TYPE_CHECKING:
    import os
    from collections.abc import Iterable

_TIMEOUT = 10


class _State:
    """Directory of the store, and how many times it has changed."""

    directory: Path | None = None
    generation: int = 0


def store_generation() -> int:
    """Return a number that changes when the stored files may have."""
    return _State.generation


def _set_directory(directory: Path | None) -> None:
    _State.directory = directory
    _State.generation += 1


def _get_directory() -> Path:
    if _State.directory is None:
        raise RuntimeError("The store is off; call use_store() first")
    return _State.directory


def _find_directory_default() -> str:
    """Return the cache directory of the user for this package."""
    try:
        from platformdirs import user_cache_dir
    except ImportError as exc:
        raise ImportError(
            "platformdirs is required for the default directory of the "
            'store. Install with: pip install "oeis-tools[store]", or '
            'choose a directory: use_store("a/directory")'
        ) from exc
    return user_cache_dir("oeis-tools", appauthor=False)


def use_store(path: str | os.PathLike[str] | None = None) -> Path:
    """Turn the store on for the session.

    Parameters
    ----------
    path : str, PathLike or None
        Directory of the store, created when the first file is stored.
        By default, the cache directory of the user, which needs the
        extra `store`. Use a directory of its own, not your clone of
        oeisdata: the store adds files to it.

    Returns
    -------
    path : Path
        Directory of the store.

    Raises
    ------
    ImportError
        If `path` is None and platformdirs is not installed.
    """
    if path is None:
        path = _find_directory_default()
    directory = Path(path).expanduser().absolute()
    _set_directory(directory)
    return directory


def stop_store() -> None:
    """Turn the store off. The stored files stay on disk."""
    _set_directory(None)


def _parse(text: str, oeis_id: str) -> list[tuple[int, int]]:
    """Return the records; raise ValueError if malformed or empty."""
    name = oeis_bfile(oeis_id)
    records = list(iterate_records(text, name))
    if not records:
        raise ValueError(f"{name} has no terms")
    return records


def _read(path: Path) -> str:
    """Read a stored b-file. Only its comments can have odd bytes."""
    return path.read_text(encoding="utf-8", errors="replace")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _read_dates(path_bfile: Path) -> dict[str, Any]:
    """Return the dates of a b-file; none if it was not stored here."""
    try:
        dates = json.loads(
            path_bfile.with_suffix(".json").read_text(encoding="utf-8")
        )
    except (FileNotFoundError, ValueError):
        return {}
    return dates if isinstance(dates, dict) else {}


def _write_dates(path_bfile: Path, dates: dict[str, Any]) -> None:
    write_text(
        json.dumps(dates, indent=2) + "\n", path_bfile.with_suffix(".json")
    )


def _save(path_bfile: Path, response: requests.Response) -> None:
    """Store a b-file as published, and its dates."""
    write_bytes(response.content, path_bfile)
    now = _now()
    _write_dates(
        path_bfile,
        {
            "etag": response.headers.get("ETag"),
            "last_modified": response.headers.get("Last-Modified"),
            "downloaded": now,
            "checked": now,
        },
    )


def load_records(oeis_id: str) -> list[tuple[int, int]]:
    """Read a b-file from the store or, if it is not there, the OEIS.

    A download is stored if the store is on. A stored file that is
    damaged is downloaded again.

    Parameters
    ----------
    oeis_id : str
        OEIS ID.

    Returns
    -------
    records : list[tuple[int, int]]
        `(n, a(n))`, in the order of the file.

    Raises
    ------
    requests.RequestException
        If the download fails.
    ValueError
        If the b-file is malformed or has no terms.
    """
    path_bfile = None
    if _State.directory is not None:
        path_bfile = make_path_bfile(oeis_id, _State.directory)
        if path_bfile.is_file():
            try:
                return _parse(_read(path_bfile), oeis_id)
            except ValueError:
                pass  # download it again
    response = requests.get(oeis_url(oeis_id, fmt="bfile"), timeout=_TIMEOUT)
    response.raise_for_status()
    records = _parse(response.text, oeis_id)
    if path_bfile is not None:
        _save(path_bfile, response)
    return records


def _stored_ids() -> list[str]:
    """Return the IDs of the b-files with a JSON file, in order."""
    return sorted(
        f"A{path.stem[1:]}"
        for path in _get_directory().glob("files/A*/b*.json")
        if path.with_suffix(".txt").is_file()
    )


def _select_ids(ids: str | Iterable[str] | None) -> list[str]:
    """Return the IDs given, or all the stored ones."""
    if ids is None:
        return _stored_ids()
    if isinstance(ids, str):
        ids = [ids]
    return list(dict.fromkeys(map(normalize_oeis_id, ids)))


def store_info() -> list[dict[str, Any]]:
    """List the stored files.

    Returns
    -------
    files : list[dict[str, Any]]
        For each b-file, in order of ID: `id`; `path`; `size`, in bytes;
        `last_modified`, the date that the OEIS gave, or None;
        `downloaded`; and `checked`, when the OEIS last said that it was
        current. The last two are ISO 8601 dates, in UTC.

    Raises
    ------
    RuntimeError
        If the store is off.
    """
    files = []
    for oeis_id in _stored_ids():
        path = make_path_bfile(oeis_id, _get_directory())
        dates = _read_dates(path)
        files.append(
            {
                "id": oeis_id,
                "path": path,
                "size": path.stat().st_size,
                "last_modified": dates.get("last_modified"),
                "downloaded": dates.get("downloaded"),
                "checked": dates.get("checked"),
            }
        )
    return files


def _update(oeis_id: str) -> str:
    """Update one b-file and return what happened."""
    path_bfile = make_path_bfile(oeis_id, _get_directory())
    dates = _read_dates(path_bfile) if path_bfile.is_file() else {}
    # The OEIS can go back to an older version of a b-file, with an
    # older date. The ETag, which goes first in HTTP, finds that change.
    headers = {
        "If-None-Match": dates.get("etag"),
        "If-Modified-Since": dates.get("last_modified"),
    }
    try:
        response = requests.get(
            oeis_url(oeis_id, fmt="bfile"),
            timeout=_TIMEOUT,
            headers={name: value for name, value in headers.items() if value},
        )
        if response.status_code == requests.codes.not_modified:
            _write_dates(path_bfile, {**dates, "checked": _now()})
            return "unchanged"
        response.raise_for_status()
        _parse(response.text, oeis_id)
    except (requests.RequestException, ValueError) as exc:
        return f"failed: {exc}"
    _save(path_bfile, response)
    return "updated"


def update_store(ids: str | Iterable[str] | None = None) -> dict[str, str]:
    """Download the stored files that have changed in the OEIS.

    It sends one request for each file, with If-None-Match and
    If-Modified-Since, so a file that has not changed is not downloaded
    again. A failed or malformed download never replaces a good copy.

    Parameters
    ----------
    ids : str, Iterable[str] or None
        OEIS IDs to update. One that is not stored yet is downloaded. By
        default, all the stored ones.

    Returns
    -------
    results : dict[str, str]
        By ID, "updated", "unchanged" or "failed: " and the reason.

    Raises
    ------
    RuntimeError
        If the store is off.
    ValueError
        If an ID is invalid.
    """
    _get_directory()
    results = {oeis_id: _update(oeis_id) for oeis_id in _select_ids(ids)}
    _State.generation += 1
    return results


def clear_store(ids: str | Iterable[str] | None = None) -> list[str]:
    """Delete stored files.

    It deletes only the b-files that the store downloaded, which have a
    JSON file with their dates, and those JSON files.

    Parameters
    ----------
    ids : str, Iterable[str] or None
        OEIS IDs to delete. By default, all the stored ones.

    Returns
    -------
    deleted : list[str]
        OEIS IDs of the deleted files.

    Raises
    ------
    RuntimeError
        If the store is off.
    ValueError
        If an ID is invalid.
    """
    stored = set(_stored_ids())
    deleted = [oeis_id for oeis_id in _select_ids(ids) if oeis_id in stored]
    for oeis_id in deleted:
        path_bfile = make_path_bfile(oeis_id, _get_directory())
        path_bfile.unlink()
        path_bfile.with_suffix(".json").unlink()
    _State.generation += 1
    return deleted
