# SPDX-License-Identifier: MIT
# Organization: MathOpenTools
# Copyright (c) 2026 Hunter Hogan

"""Test the store of b-files. Nothing here uses the network."""

from __future__ import annotations

import json
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import requests

from oeis_tools import (
    BFile,
    Sequence,
    clear_store,
    stop_store,
    store_info,
    update_store,
    use_store,
)
from oeis_tools.triangles import clear_triangle_cache, get_triangle

CONTENTS = "# Fibonacci\n0 0\n1 1\n2 1\n"
DATE = "Wed, 02 Sep 2026 04:27:57 GMT"


class Server:
    """A replacement of ``requests.get`` that counts the requests."""

    def __init__(self) -> None:
        self.contents = CONTENTS
        self.etag = '"1"'
        self.failure: Exception | None = None
        self.requests: list[tuple[str, dict[str, str]]] = []

    def get(
        self,
        url: str,
        timeout: float,
        headers: dict[str, str] | None = None,
    ) -> requests.Response:
        """Answer as the OEIS."""
        headers = headers or {}
        self.requests.append((url, headers))
        if self.failure:
            raise self.failure
        response = requests.Response()
        response.encoding = "utf-8"
        response.status_code = 200
        response._content = self.contents.encode()
        response.headers.update({"ETag": self.etag, "Last-Modified": DATE})
        if headers.get("If-None-Match") == self.etag:
            response.status_code = 304
            response._content = b""
        return response


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch) -> Iterator[Server]:
    """Answer the requests, and turn the store off at the end."""
    replacement = Server()
    monkeypatch.setattr("requests.get", replacement.get)
    clear_triangle_cache()
    yield replacement
    stop_store()
    clear_triangle_cache()


@pytest.fixture
def path_bfile(tmp_path: Path, server: Server) -> Path:
    """Turn the store on and return the path of b000045.txt."""
    path = use_store(tmp_path / "store")
    return path / "files" / "A000" / "b000045.txt"


def test_off_by_default(server: Server, tmp_path: Path) -> None:
    """Write nothing, and download every time."""
    BFile("A000045")
    BFile("A000045")
    assert len(server.requests) == 2
    for function in (store_info, update_store, clear_store):
        with pytest.raises(RuntimeError, match="use_store"):
            function()


def test_default_directory(
    server: Server, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Use the cache directory of the user, and create it later."""
    monkeypatch.setattr(
        "platformdirs.user_cache_dir",
        lambda name, appauthor: str(tmp_path / name),
    )
    assert use_store() == tmp_path / "oeis-tools"
    assert store_info() == []
    assert not (tmp_path / "oeis-tools").exists()


def test_without_platformdirs(
    server: Server, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Need platformdirs only for the default directory."""
    monkeypatch.setitem(sys.modules, "platformdirs", None)
    with pytest.raises(ImportError, match=r"oeis-tools\[store\]"):
        use_store()
    with pytest.raises(RuntimeError, match="use_store"):
        store_info()
    assert use_store(tmp_path) == tmp_path
    BFile("A000045")
    assert [info["id"] for info in store_info()] == ["A000045"]


def test_bfile_is_stored(server: Server, path_bfile: Path) -> None:
    """Keep the b-file as published, and read it the next times."""
    first = BFile("A000045")
    server.failure = requests.ConnectionError("offline")
    second = BFile("A000045")
    assert first.data == second.data == [0, 1, 1]
    assert first.indices == second.indices == [0, 1, 2]
    assert second.error is None
    assert len(server.requests) == 1
    assert path_bfile.read_bytes() == CONTENTS.encode()
    dates = json.loads(path_bfile.with_suffix(".json").read_text())
    assert dates["last_modified"] == DATE
    assert dates["downloaded"] == dates["checked"]


def test_sequence_and_triangles_use_the_store(
    server: Server, path_bfile: Path
) -> None:
    server.contents = "1 1\n2 1\n3 1\n"
    record: dict[str, Any] = {"number": 1263, "data": "1,1,1"}
    assert get_triangle("A001263") == {1: [1], 2: [1, 1]}
    assert Sequence.from_record(record).bfile.data == [1, 1, 1]
    assert len(server.requests) == 1


def test_triangles_after_turning_the_store_on(
    server: Server, tmp_path: Path
) -> None:
    """Store the b-file even if its terms were already in memory."""
    server.contents = "1 1\n2 1\n3 1\n"
    get_triangle("A001263")
    use_store(tmp_path)
    get_triangle("A001263")
    assert [file["id"] for file in store_info()] == ["A001263"]
    server.contents, server.etag = "1 1\n2 1\n3 1\n4 1\n", '"2"'
    update_store()
    assert get_triangle("A001263") == {1: [1], 2: [1, 1], 3: [1]}


@pytest.mark.parametrize("contents", ["<html>\n", "# no terms\n"])
def test_malformed_download_is_not_stored(
    server: Server, path_bfile: Path, contents: str
) -> None:
    server.contents = contents
    assert isinstance(BFile("A000045").error, ValueError)
    assert not path_bfile.exists()


def test_damaged_file_is_downloaded_again(
    server: Server, path_bfile: Path
) -> None:
    BFile("A000045")
    path_bfile.write_text("0 0\n1", encoding="utf-8")
    assert BFile("A000045").data == [0, 1, 1]
    assert path_bfile.read_bytes() == CONTENTS.encode()


def test_store_info(server: Server, path_bfile: Path) -> None:
    BFile("A001263")
    BFile("A000045")
    first, second = store_info()
    assert (first["id"], second["id"]) == ("A000045", "A001263")
    assert first["path"] == path_bfile
    assert first["size"] == len(CONTENTS)
    assert first["last_modified"] == DATE
    assert first["downloaded"].endswith("+00:00")


def test_update_store(server: Server, path_bfile: Path) -> None:
    """Download only a file that has changed."""
    BFile("A000045")
    assert update_store() == {"A000045": "unchanged"}
    assert server.requests[-1][1] == {
        "If-None-Match": '"1"',
        "If-Modified-Since": DATE,
    }
    assert path_bfile.read_bytes() == CONTENTS.encode()

    server.contents, server.etag = CONTENTS + "3 2\n", '"2"'
    assert update_store() == {"A000045": "updated"}
    assert BFile("A000045").data == [0, 1, 1, 2]
    assert update_store("a000045") == {"A000045": "unchanged"}
    assert update_store(["A000108"]) == {"A000108": "updated"}
    assert server.requests[-1][1] == {}


def test_update_store_keeps_the_good_copy(
    server: Server, path_bfile: Path
) -> None:
    BFile("A000045")
    dates = path_bfile.with_suffix(".json").read_text()
    server.contents, server.etag = "<html>\n", '"2"'
    assert update_store()["A000045"].startswith("failed: b000045.txt, line 1")
    server.failure = requests.ConnectionError("offline")
    assert update_store() == {"A000045": "failed: offline"}
    assert path_bfile.read_bytes() == CONTENTS.encode()
    assert path_bfile.with_suffix(".json").read_text() == dates


def test_damaged_dates(server: Server, path_bfile: Path) -> None:
    """Download the file again if its dates cannot be read."""
    BFile("A000045")
    path_bfile.with_suffix(".json").write_text("{", encoding="utf-8")
    assert store_info()[0]["downloaded"] is None
    assert update_store() == {"A000045": "updated"}
    assert store_info()[0]["last_modified"] == DATE


def test_clear_store(server: Server, path_bfile: Path) -> None:
    """Delete the stored files, but not a b-file of the user."""
    for oeis_id in ("A000045", "A000108", "A001263"):
        BFile(oeis_id)
    own = path_bfile.with_name("b000682.txt")
    own.write_text("1 1\n", encoding="utf-8")
    assert clear_store("a000045") == ["A000045"]
    assert not path_bfile.exists()
    assert clear_store() == ["A000108", "A001263"]
    assert clear_store(["A000682"]) == []
    assert own.exists()
    assert list(own.parent.iterdir()) == [own]
