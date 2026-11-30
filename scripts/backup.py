"""Database-scoped, checksummed backup. Quiesce writers for a consistent DB dump."""

import argparse
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from database_archive import checksum, database_name, run_tool


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output_dir", nargs="?", type=Path, default=Path("backups"))
    parser.add_argument("--database", default=os.environ.get("MONGO_DB_NAME"))
    args = parser.parse_args()
    if not args.database:
        parser.error("--database or MONGO_DB_NAME is required")
    database = database_name(args.database)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    name = (
        database
        + "-"
        + datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        + "-"
        + uuid4().hex[:8]
    )
    archive = args.output_dir / (name + ".archive.gz")
    pending = archive.with_suffix(archive.suffix + ".partial")
    try:
        run_tool(
            "mongodump",
            os.environ.get("MONGO_URI", ""),
            ["--db", database, "--archive=" + str(pending), "--gzip"],
        )
        if not pending.is_file() or pending.stat().st_size == 0:
            raise RuntimeError("mongodump produced no archive")
        pending.replace(archive)
        manifest = {
            "database": database,
            "sha256": checksum(archive),
            "created_at": datetime.now(UTC).isoformat(),
            "consistency": "writers-must-be-quiesced",
        }
        archive.with_suffix(archive.suffix + ".json").write_text(
            json.dumps(manifest, indent=2), encoding="utf-8"
        )
        print("Backup archive and SHA-256 receipt written to " + str(archive))
    finally:
        pending.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
