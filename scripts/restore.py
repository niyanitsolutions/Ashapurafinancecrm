"""Validate a database archive; restoring requires an explicit target and --apply."""

import argparse
import json
import os
from pathlib import Path

from database_archive import checksum, database_name, run_tool


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--target-database", required=True)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--drop", action="store_true")
    parser.add_argument("--confirm-target")
    args = parser.parse_args()
    target = database_name(args.target_database)
    if args.drop and (not args.apply or args.confirm_target != target):
        parser.error(
            "--drop requires --apply and --confirm-target matching the exact target"
        )
    manifest = json.loads(
        args.archive.with_suffix(args.archive.suffix + ".json").read_text(
            encoding="utf-8"
        )
    )
    source = database_name(manifest["database"])
    if checksum(args.archive) != manifest["sha256"]:
        raise ValueError("Archive checksum mismatch; restore refused")
    print(f"Validated archive: {source} -> {target}; destructive drop: {args.drop}")
    if not args.apply:
        print(
            "Dry run only; no database connection or write performed. Add --apply to restore."
        )
        return
    arguments = [
        "--archive=" + str(args.archive),
        "--gzip",
        "--nsInclude=" + source + ".*",
        "--nsFrom=" + source + ".*",
        "--nsTo=" + target + ".*",
        "--stopOnError",
    ]
    if args.drop:
        arguments.append("--drop")
    run_tool("mongorestore", os.environ.get("MONGO_URI", ""), arguments)
    print("Restore completed into " + target)


if __name__ == "__main__":
    main()
