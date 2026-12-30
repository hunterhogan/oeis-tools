# SPDX-License-Identifier: MIT
# Organization: MathOpenTools
# Copyright (c) 2026 Hunter Hogan

"""Write files without leaving an incomplete one."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path


def write_bytes(contents: bytes, path: Path) -> Path:
    """Write a file in one step, creating its missing directories.

    The contents go to a temporary file in the same directory, which
    then replaces `path`. If the writing fails, `path` does not change.

    Parameters
    ----------
    contents : bytes
        Complete contents of the file.
    path : Path
        File to create or replace.

    Returns
    -------
    path : Path
        The supplied path.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = path.stat().st_mode & 0o777 if path.exists() else 0o644
    descriptor, name = tempfile.mkstemp(
        prefix=f".{path.name}.", dir=path.parent
    )
    try:
        with open(descriptor, "wb") as stream:
            stream.write(contents)
        os.chmod(name, mode)
        os.replace(name, path)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise
    return path


def write_text(contents: str, path: Path) -> Path:
    """Write UTF-8 text as `write_bytes`, with the newlines as given."""
    return write_bytes(contents.encode("utf-8"), path)
