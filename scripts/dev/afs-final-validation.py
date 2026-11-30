"""Owned loopback replica set for final regression; never uses an app database."""

import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen
from uuid import uuid4

from pymongo import MongoClient
from pymongo.errors import ConnectionFailure
from pymongo.uri_parser import parse_uri

root = Path(__file__).resolve().parents[2]
run = root / "scripts/dev/.local-run"
data = run / ("permission-final-" + uuid4().hex)
data.mkdir(parents=True)
port = int(os.environ.get("AFS_FINAL_MONGO_PORT", "27941"))
label = os.environ.get("AFS_FINAL_RUN_LABEL", "afs-final-integrated-browser")
(run / (label + ".exit")).unlink(missing_ok=True)
previews = []
preview_logs = []
external_uri = os.environ.get("AFS_VALIDATION_MONGO_URI")
if external_uri:
    assert all(
        host in {"127.0.0.1", "localhost", "::1"}
        for host, _ in parse_uri(external_uri)["nodelist"]
    ), "Validation only accepts loopback databases"
mongo = None
if not external_uri:
    mongo = subprocess.Popen(
        [
            "C:/Program Files/MongoDB/Server/8.2/bin/mongod.exe",
            "--dbpath",
            str(data),
            "--bind_ip",
            "127.0.0.1",
            "--port",
            str(port),
            "--replSet",
            "afs_final",
            "--wiredTigerCacheSizeGB",
            "0.25",
            "--oplogSize",
            "64",
            "--logpath",
            str(data / "mongo.log"),
        ],
        creationflags=subprocess.CREATE_NO_WINDOW,
    )

env = {
    **os.environ,
    "DEBUG": "false",
    "PYTHONPATH": str(root / "backend"),
    "AFS_ASSIGNMENT_BROWSER": "1",
    "AFS_DC_CORRECTION_BROWSER": "1",
    "AFS_HANDOVER_BROWSER": "1",
    "AFS_FINAL_PERMISSION_BROWSER": "1",
}
uri = (
    external_uri
    or f"mongodb://127.0.0.1:{port}/?replicaSet=afs_final&socketTimeoutMS=15000"
)
env.update(AFS_INVOICE_TEST_MONGO_URI=uri, AFS_PIN_TEST_MONGO_URI=uri)
exit_code = 1
connection = None
try:
    connection = MongoClient(
        external_uri or f"mongodb://127.0.0.1:{port}/?directConnection=true",
        serverSelectionTimeoutMS=500,
    )
    for _ in range(60):
        try:
            connection.admin.command("ping")
            break
        except ConnectionFailure:
            time.sleep(0.25)
    if not external_uri:
        connection.admin.command(
            "replSetInitiate",
            {"_id": "afs_final", "members": [{"_id": 0, "host": f"127.0.0.1:{port}"}]},
        )
        for _ in range(120):
            if connection.admin.command("hello").get("isWritablePrimary"):
                break
            time.sleep(0.25)
    if any("_browser.py" in arg for arg in sys.argv[1:]):
        for preview_port in (5175, 5176):
            with socket.socket() as probe:
                probe.settimeout(0.2)
                listening = probe.connect_ex(("127.0.0.1", preview_port)) == 0
            if not listening:
                preview_log = (run / f"{label}-preview-{preview_port}.log").open(
                    "w", encoding="utf-8"
                )
                preview_logs.append(preview_log)
                preview = subprocess.Popen(
                    [
                        str(
                            root / "frontend/node_modules/.cache/voice-node22/node.exe"
                        ),
                        str(root / "frontend/node_modules/vite/bin/vite.js"),
                        "preview",
                        "--host",
                        "127.0.0.1",
                        "--port",
                        str(preview_port),
                        "--strictPort",
                    ],
                    cwd=root / "frontend",
                    stdout=preview_log,
                    stderr=subprocess.STDOUT,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
                previews.append(preview)
            for _ in range(150):
                try:
                    with urlopen(
                        f"http://127.0.0.1:{preview_port}/login", timeout=1
                    ) as response:
                        if response.status == 200:
                            break
                except (URLError, TimeoutError):
                    time.sleep(0.1)
            else:
                raise RuntimeError(
                    f"Production preview failed on owned loopback port {preview_port}"
                )
    command = [
        sys.executable,
        "-m",
        "pytest",
        "-c",
        "backend/pyproject.toml",
        *sys.argv[1:],
        "-q",
        "--tb=short",
        "-s",
    ]
    with (run / (label + ".log")).open("w", encoding="utf-8") as log:
        result = subprocess.run(
            command,
            cwd=root,
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
            check=False,
        )
    (run / (label + ".pytest.exit")).write_text(str(result.returncode))
    exit_code = result.returncode
    print((run / (label + ".log")).read_text(encoding="utf-8")[-6500:])
except Exception as error:  # noqa: BLE001 -- record failure and clean up owned processes
    print("Validation harness error: " + type(error).__name__)
    exit_code = 1
finally:
    cleanup_errors = []
    for process in [*previews, *([mongo] if mongo is not None else [])]:
        if process.poll() is not None:
            continue
        try:
            process.terminate()
            try:
                process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=15)
        except (OSError, subprocess.TimeoutExpired) as error:
            cleanup_errors.append(type(error).__name__)
    for preview_log in preview_logs:
        preview_log.close()
    if connection is not None:
        connection.close()
    if cleanup_errors:
        print("Owned process cleanup failed: " + ", ".join(cleanup_errors))
        exit_code = 1
    (run / (label + ".exit")).write_text(str(exit_code))
sys.exit(exit_code)
