# SPDX-License-Identifier: MIT
# Organization: MathOpenTools
# Copyright (c) 2026 Hunter Hogan

"""Test the clone of oeisdata with small local repositories.

Git makes the partial and sparse clone, as a user would.
"""

from __future__ import annotations

import builtins
import importlib
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from oeis_tools.oeisdata import read_terms_published
from oeis_tools.oeisdata_clone import (
    add_sparse_checkout,
    copy_oeisdata,
    pull_oeisdata,
    update_oeisdata,
)
from oeis_tools.terms import read_terms, update_terms

needs_git = pytest.mark.skipif(
    shutil.which("git") is None, reason="Git makes the clone"
)


def git(path: Path, *arguments: str) -> str:
    """Run Git in a directory and return its output."""
    settings = ("user.name=t", "user.email=t@example.com", "gc.auto=0")
    options = [part for setting in settings for part in ("-c", setting)]
    return subprocess.run(
        ["git", *options, "-c", "commit.gpgSign=false", *arguments],
        cwd=path,
        check=True,
        capture_output=True,
        text=True,
    ).stdout


def commit(path: Path, files: dict[str, str]) -> None:
    """Write files in a repository and commit them."""
    for name, contents in files.items():
        file = path / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(contents.encode())
    git(path, "add", "--all")
    git(path, "commit", "--quiet", "--message", "Update")


@pytest.fixture
def path_origin(tmp_path: Path) -> Path:
    """Return a repository like oeisdata. A400429 has no b-file."""
    path = tmp_path / "origin"
    path.mkdir()
    git(path, "init", "--quiet", "--initial-branch=main")
    git(path, "config", "uploadpack.allowFilter", "true")
    git(path, "config", "uploadpack.allowAnySHA1InWant", "true")
    commit(
        path,
        {
            "seq/A000/A000045.seq": "%S A000045 0,1,1\n%O A000045 0,4\n",
            "files/A000/b000045.txt": "0 0\n1 1\n2 1\n",
            "seq/A000/A000682.seq": "%S A000682 1,1\n%O A000682 1,3\n",
            "files/A000/b000682.txt": "1 1\n2 1\n3 2\n",
            "seq/A400/A400429.seq": "%S A400429 11,13\n%O A400429 2,1\n",
        },
    )
    return path


@pytest.fixture
def path_clone(path_origin: Path, tmp_path: Path) -> Path:
    """Return a partial and sparse clone, without any sequence."""
    git(
        tmp_path,
        *("clone", "--quiet", "--filter=blob:none", "--sparse"),
        *(path_origin.as_uri(), "clone"),
    )
    return tmp_path / "clone"


def list_files(path: Path) -> list[str]:
    """Return the relative paths of the files, except those of Git."""
    return sorted(
        file.relative_to(path).as_posix()
        for file in path.rglob("*")
        if file.is_file() and ".git" not in file.parts
    )


@needs_git
def test_add_sparse_checkout(path_clone: Path) -> None:
    """Download only the files of the sequences, and leave Git clean."""
    assert list_files(path_clone) == []
    assert add_sparse_checkout([" a000682"], path_clone) == path_clone
    files = ["files/A000/b000682.txt", "seq/A000/A000682.seq"]
    assert list_files(path_clone) == files
    assert git(path_clone, "status", "--porcelain") == ""


@needs_git
def test_add_sparse_checkout_offline(
    path_origin: Path, path_clone: Path
) -> None:
    """Use no network if the clone has the sequences."""
    add_sparse_checkout(["A000682"], path_clone)
    path_origin.rename(path_origin.with_name("moved"))
    add_sparse_checkout(["A000682"], path_clone)


@needs_git
def test_copy_oeisdata(path_clone: Path, tmp_path: Path) -> None:
    """Copy the sequences given, with or without a b-file."""
    path = tmp_path / "copy"
    ids = iter(["A000682", "A400429"])
    assert copy_oeisdata(ids, path_clone, path) == path
    assert list_files(path) == [
        "files/A000/b000682.txt",
        "seq/A000/A000682.seq",
        "seq/A400/A400429.seq",
    ]
    assert read_terms_published("A000682", path) == {1: 1, 2: 1, 3: 2}
    assert read_terms_published("A400429", path) == {2: 11, 3: 13}


@needs_git
def test_pull_oeisdata(path_origin: Path, path_clone: Path) -> None:
    """Get the changes of the sequences that the clone has."""
    add_sparse_checkout(["A000682"], path_clone)
    commit(path_origin, {"files/A000/b000682.txt": "1 1\n2 1\n3 2\n4 4\n"})
    pull_oeisdata(path_clone)
    terms = read_terms_published("A000682", path_clone)
    assert terms == {1: 1, 2: 1, 3: 2, 4: 4}
    assert git(path_clone, "status", "--porcelain") == ""


@needs_git
def test_update_oeisdata(
    path_origin: Path, path_clone: Path, tmp_path: Path
) -> None:
    """Get the new terms, and remove them from the computed ones."""
    path, path_terms = tmp_path / "copy", tmp_path / "terms"
    ids = ["a000682", "A400429", "A999999"]
    update_terms("A000682", {4: 4, 5: 10}, path_terms)
    update_terms("A400429", {3: 13}, path_terms)

    update_oeisdata(ids, path_clone, path, path_terms)
    assert list_files(path_terms) == ["files/A000/b000682.txt"]
    assert not (path_terms / "files" / "A400").exists()
    assert read_terms("A000682", path_terms) == {4: 4, 5: 10}

    commit(path_origin, {"files/A000/b000682.txt": "1 1\n2 1\n3 2\n4 4\n"})
    assert update_oeisdata(ids, path_clone, path, path_terms) == path
    assert read_terms_published("A000682", path) == {1: 1, 2: 1, 3: 2, 4: 4}
    assert read_terms("A000682", path_terms) == {5: 10}


def test_missing_extra(monkeypatch: pytest.MonkeyPatch) -> None:
    """Say which extra to install."""
    import_module = builtins.__import__

    def fail(name: str, *arguments: object, **keywords: object) -> object:
        if name.startswith("dulwich"):
            raise ImportError(name)
        return import_module(name, *arguments, **keywords)

    monkeypatch.delitem(sys.modules, "oeis_tools.oeisdata_clone")
    monkeypatch.setattr(builtins, "__import__", fail)
    with pytest.raises(ImportError, match=r"oeis-tools\[oeisdata\]"):
        importlib.import_module("oeis_tools.oeisdata_clone")
