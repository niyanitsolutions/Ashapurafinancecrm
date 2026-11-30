"""Backup/restore guardrails do not connect to any database."""

import json
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import database_archive
import restore


@pytest.mark.parametrize(
    "name", ["admin", "local", "config", "", "unsafe.name", "../db"]
)
def test_system_and_ambiguous_database_names_are_refused(name):
    with pytest.raises(ValueError):
        database_archive.database_name(name)


def test_restore_dry_run_verifies_checksum_without_running_tools(
    tmp_path, monkeypatch, capsys
):
    archive = tmp_path / "test.archive.gz"
    archive.write_bytes(b"synthetic archive")
    archive.with_suffix(".gz.json").write_text(
        json.dumps(
            {"database": "source_test", "sha256": database_archive.checksum(archive)}
        )
    )
    monkeypatch.setattr(
        sys, "argv", ["restore.py", str(archive), "--target-database", "fresh_test"]
    )
    monkeypatch.setattr(
        restore, "run_tool", lambda *a: pytest.fail("Dry run must not run mongorestore")
    )
    restore.main()
    assert "Dry run only" in capsys.readouterr().out
    archive.write_bytes(b"tampered")
    with pytest.raises(ValueError, match="checksum"):
        restore.main()


def test_drop_requires_exact_target_confirmation(monkeypatch):
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "restore.py",
            "missing.gz",
            "--target-database",
            "fresh_test",
            "--apply",
            "--drop",
            "--confirm-target",
            "different_test",
        ],
    )
    with pytest.raises(SystemExit) as error:
        restore.main()
    assert error.value.code == 2
