"""Real production bundle, real API and disposable replica; external HTTP aborted."""

import asyncio
import json
import os
import socket
from pathlib import Path

import httpx
import pytest
import uvicorn
from test_common_qr_reviews import BASE
from test_common_qr_reviews import mock_db as db_fixture
from test_common_qr_reviews import partner_replica_db as replica_fixture

mock_db = db_fixture
partner_replica_db = replica_fixture


@pytest.mark.skipif(
    os.environ.get("AFS_QR_BROWSER_CHECK") != "1",
    reason="Opt-in disposable browser checks",
)
async def test_browser_real_api_all_ratings_four_widths(
    client, mock_db, mock_redis, owner_headers, monkeypatch
):
    def port():
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            return listener.getsockname()[1]

    assert mock_db.name == "afs_partner_creation_test"
    assert mock_db.client.address[0] in {"localhost", "127.0.0.1", "::1"}
    root = Path(__file__).resolve().parents[2]
    assert (root / "frontend/dist/index.html").is_file()
    api_port, ui_port = port(), port()
    from app.config.settings import get_settings
    from app.features.google_reviews.catalog import install
    from app.features.google_reviews.schemas import ReviewSettings

    await install(mock_db)
    monkeypatch.setattr(
        get_settings(), "frontend_base_url", f"http://127.0.0.1:{ui_port}"
    )
    await client.put(
        BASE + "/google-reviews/settings",
        headers=owner_headers,
        json=ReviewSettings(
            google_review_url="https://search.google.com/local/writereview?placeid=ChIJkZAbnW9trjsR0TuzT-aQ"
        ).model_dump(),
    )
    reviews = (
        await client.post(BASE + "/common-qr/reviews", headers=owner_headers)
    ).json()["data"]
    registration = (
        await client.post(BASE + "/common-qr/registration", headers=owner_headers)
    ).json()["data"]
    server = uvicorn.Server(
        uvicorn.Config(
            client._transport.app,
            host="127.0.0.1",
            port=api_port,
            lifespan="off",
            log_level="error",
        )
    )
    serving = asyncio.create_task(server.serve())
    node = str(root / "frontend/node_modules/.cache/voice-node22/node.exe")
    preview = browser = None
    try:
        for _ in range(100):
            if server.started:
                break
            await asyncio.sleep(0.05)
        assert server.started
        preview = await asyncio.create_subprocess_exec(
            node,
            "node_modules/vite/bin/vite.js",
            "preview",
            "--host",
            "127.0.0.1",
            "--port",
            str(ui_port),
            "--strictPort",
            cwd=root / "frontend",
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        async with httpx.AsyncClient() as local:
            for _ in range(100):
                try:
                    if (
                        await local.get(f"http://127.0.0.1:{ui_port}")
                    ).status_code == 200:
                        break
                except httpx.TransportError:
                    pass
                await asyncio.sleep(0.1)
        results = []
        for width in (390, 768, 1366, 1920):
            await mock_redis.flushdb()
            env = dict(
                os.environ,
                AFS_QR_WIDTH=str(width),
                AFS_QR_API_PORT=str(api_port),
                AFS_QR_UI_PORT=str(ui_port),
                AFS_QR_WORLD=json.dumps(
                    {
                        "review_id": reviews["public_id"],
                        "registration_id": registration["public_id"],
                        "registration_url": registration["url"],
                        "review_url": reviews["url"],
                    }
                ),
            )
            browser = await asyncio.create_subprocess_exec(
                node,
                str(root / "scripts/common-qr-reviews-browser-check.mjs"),
                cwd=root,
                env=env,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
            )
            output, _ = await asyncio.wait_for(browser.communicate(), 300)
            assert browser.returncode == 0, output.decode(errors="replace")
            results.append(json.loads(output))
            import zxingcpp
            from PIL import Image

            for purpose, qr in (("review", reviews), ("registration", registration)):
                artwork = (
                    root
                    / f"frontend/node_modules/.cache/common-qr-validation/browser/{width}-{purpose}-artwork.png"
                )
                decoded = zxingcpp.read_barcodes(Image.open(artwork).convert("RGB"))
                assert len(decoded) == 1 and decoded[0].text == qr["url"]

        assert await mock_db.google_review_feedback.count_documents({}) == 20
        rows = await mock_db.google_review_feedback.find({}).to_list(20)
        assert {r["rating"] for r in rows} == {1, 2, 3, 4, 5}
        assert all(
            r["comment"]
            == (
                "Loan processing was delayed."
                if r["rating"] == 2
                else "Excellent service. The team explained everything clearly and helped me with my loan."
                if r["rating"] == 5
                else r["comment"]
            )
            and (r["rating"] in {2, 5} or "Customer-edited" in r["comment"])
            for r in rows
        )
        report = (
            root
            / "frontend/node_modules/.cache/common-qr-validation/browser/results.json"
        )
        report.write_text(json.dumps(results, indent=2), encoding="utf-8")
        print(json.dumps(results))
    finally:
        for process in (browser, preview):
            if process and process.returncode is None:
                process.terminate()
                await process.wait()
        server.should_exit = True
        await serving
