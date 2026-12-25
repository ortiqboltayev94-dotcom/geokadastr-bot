import asyncio
import runpy
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from aiogram import Bot
from aiogram.methods import SendMessage
from fastapi.testclient import TestClient

import database
import geokadastr_bot as runner
from game_api import db
from render_service import HOOK_PATH, MAX_UPDATE_BYTES, create_app

URL = "https://example.onrender.com"
HEADER = "X-Telegram-Bot-Api-Secret-Token"


@pytest.fixture
def bot(monkeypatch, tmp_path):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "users.db")
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "game.db")
    bot = Bot("123456:fake-test-only")
    bot.get_webhook_info = AsyncMock(return_value=SimpleNamespace(url=""))
    bot.set_webhook = AsyncMock(return_value=True)
    bot.delete_webhook = AsyncMock()
    bot.session.make_request = AsyncMock(return_value=True)
    bot.session.close = AsyncMock()
    return bot


def test_render_start_and_retry(bot):
    with TestClient(create_app(bot, runner.dp, URL)) as client:
        hook = bot.set_webhook.await_args.kwargs
        assert hook["url"] == URL + HOOK_PATH
        assert hook["drop_pending_updates"] is False
        assert hook["allowed_updates"] == ["message"]
        assert bot.token not in str(hook)
        assert client.get("/healthz").json() == {"ok": True}
        assert client.head("/").status_code == 200
        assert client.get("/game/app").status_code == 200
        assert client.get("/game/tiles/0_-2").json()["buildings"]
        assert db.DB_PATH.is_file()
        assert client.post(HOOK_PATH, json={}).status_code == 403
        assert client.post(HOOK_PATH, headers={HEADER: "bad"}).status_code == 403
        client.headers.update({HEADER: hook["secret_token"]})
        assert client.post(HOOK_PATH, json={}).status_code == 400
        too_big = b"x" * (MAX_UPDATE_BYTES + 1)
        assert client.post(HOOK_PATH, content=too_big).status_code == 413
        bot.session.make_request.assert_not_awaited()
        payload = {
            "update_id": 42,
            "message": {
                "message_id": 7,
                "date": 1700000000,
                "chat": {"id": 45, "type": "private"},
                "from": {"id": 45, "is_bot": False, "first_name": "Test"},
                "text": "/start",
            },
        }
        for _ in range(2):
            assert client.post(HOOK_PATH, json=payload).status_code == 200
        bot.session.make_request.assert_awaited_once()
        method = bot.session.make_request.await_args.args[1]
        assert isinstance(method, SendMessage)
        assert method.chat_id == 45 and "GeoKadastr" in method.text
        assert method.reply_markup.keyboard
    bot.delete_webhook.assert_not_awaited()
    bot.session.close.assert_awaited_once()
    bot.get_webhook_info.return_value = SimpleNamespace(url=hook["url"])
    with TestClient(create_app(bot, runner.dp, URL)) as client:
        assert bot.set_webhook.await_args.kwargs["secret_token"] == hook["secret_token"]


def test_do_not_replace_another_webhook(bot):
    bot.get_webhook_info.return_value = SimpleNamespace(
        url="https://other.example/hook"
    )
    with (
        pytest.raises(RuntimeError, match="boshqa xizmat"),
        TestClient(create_app(bot, runner.dp, URL)),
    ):
        pytest.fail("Different webhook")
    bot.set_webhook.assert_not_awaited()
    bot.session.close.assert_awaited_once()


def test_https_required(bot):
    with pytest.raises(ValueError, match="HTTPS"):
        create_app(bot, runner.dp, "http://example.org")


def test_polling_without_render(bot, monkeypatch):
    monkeypatch.setattr(runner, "BOT_TOKEN", bot.token)
    monkeypatch.setattr(runner, "RENDER_EXTERNAL_URL", "")
    monkeypatch.setattr(runner.dp, "start_polling", AsyncMock())
    asyncio.run(runner.main())
    runner.dp.start_polling.assert_awaited_once()
    assert database.DB_PATH.is_file()


def test_render_without_dotenv(monkeypatch, tmp_path):
    import config

    settings = tmp_path / "config.py"
    settings.write_bytes(Path(config.__file__).read_bytes())
    monkeypatch.setitem(sys.modules, "dotenv", None)
    monkeypatch.setenv("BOT_TOKEN", "123456:test")
    monkeypatch.setenv("RENDER_EXTERNAL_URL", URL + "/")
    monkeypatch.delenv("GAME_APP_URL", raising=False)
    monkeypatch.delenv("GAME_BASE_URL", raising=False)
    result = runpy.run_path(str(settings))
    assert result["BOT_TOKEN"] == "123456:test"
    assert result["GAME_APP_URL"] == URL + "/game/app"


def test_render_uses_assigned_port(bot, monkeypatch):
    import uvicorn

    configs = []

    async def serve(server):
        configs.append(server.config)
        server.started = True

    monkeypatch.setattr(runner, "BOT_TOKEN", bot.token)
    monkeypatch.setattr(runner, "RENDER_EXTERNAL_URL", URL)
    monkeypatch.setattr(uvicorn.Server, "serve", serve)
    monkeypatch.setenv("PORT", "8191")
    monkeypatch.setenv("IS_PULL_REQUEST", "true")
    with pytest.raises(RuntimeError, match="Preview"):
        asyncio.run(runner.main())
    monkeypatch.setenv("IS_PULL_REQUEST", "false")
    asyncio.run(runner.main())
    assert len(configs) == 1
    assert configs[0].host == "0.0.0.0"
    assert configs[0].port == 8191


@pytest.mark.parametrize(
    "text",
    ["/game", "/poyga", "/start gp", "🚁 GeoPoyga 3D", "/start gp_abcdefgh12345678"],
)
def test_game_link(bot, monkeypatch, text):
    from urllib.parse import parse_qs, urlsplit

    monkeypatch.setattr(runner, "GAME_APP_URL", URL + "/game/app")
    bot.me = AsyncMock(return_value=SimpleNamespace(username="TestGeoBot"))
    with TestClient(create_app(bot, runner.dp, URL)) as client:
        hook = bot.set_webhook.await_args.kwargs
        payload = {
            "update_id": 111,
            "message": {
                "message_id": 3,
                "date": 1700000000,
                "chat": {"id": 78, "type": "private"},
                "from": {"id": 78, "is_bot": False, "first_name": "Test"},
                "text": text,
            },
        }
        r = client.post(HOOK_PATH, json=payload, headers={HEADER: hook["secret_token"]})
        assert r.status_code == 200
        method = bot.session.make_request.await_args.args[1]
        assert isinstance(method, SendMessage) and "GeoPoyga" in method.text
        link = urlsplit(method.reply_markup.inline_keyboard[0][0].web_app.url)
        q = parse_qs(link.query)
        assert link.path == "/game/app" and q["bot"] == ["TestGeoBot"]
        assert q["v"] == ["gp3"]
        assert q.get("duel") == (
            ["abcdefgh12345678"] if text.startswith("/start gp_") else None
        )
