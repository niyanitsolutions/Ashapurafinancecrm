"""Explicit, database-scoped MongoDB archive operations; no implicit target."""

import hashlib
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path


def database_name(value: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,63}", value) or value in {
        "admin",
        "local",
        "config",
    }:
        raise ValueError(
            "Choose an explicit application database, not a system database."
        )
    return value


def checksum(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as archive:
        for chunk in iter(lambda: archive.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def run_tool(tool: str, uri: str, arguments: list[str]) -> None:
    if not uri or not uri.startswith(("mongodb://", "mongodb+srv://")):
        raise ValueError("Set MONGO_URI explicitly to the approved source/target.")
    # Database Tools accept a YAML config; JSON is a YAML subset. Credentials are
    # kept out of process arguments, reports and exception messages.
    descriptor, name = tempfile.mkstemp(prefix="afs-mongo-", suffix=".json")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as config:
            json.dump({"uri": uri}, config)
        os.chmod(name, 0o600)
        result = subprocess.run(
            [tool, "--config", name, *arguments], capture_output=True, check=False
        )
        if result.returncode:
            raise RuntimeError(
                f"{tool} failed with exit {result.returncode}; no success receipt was written."
            )
    finally:
        Path(name).unlink(missing_ok=True)
