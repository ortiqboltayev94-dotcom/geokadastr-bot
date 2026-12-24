"""Serve the Telegram webhook and Mini App on one Render HTTP port."""

import hmac
from collections import OrderedDict
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

from aiogram import Bot, Dispatcher
from aiogram.exceptions import TelegramAPIError, TelegramUnauthorizedError
from aiogram.types import Update
from fastapi import FastAPI, HTTPException, Request, Response
from pydantic import ValidationError

import database
from game_api import db as game_db
from game_api.main import app as game_app

HOOK_PATH = "/telegram/webhook"
MAX_UPDATE_BYTES = 1024 * 1024


def create_app(bot: Bot, dispatcher: Dispatcher, public_url: str) -> FastAPI:
    origin = urlsplit(public_url)
    if (
        origin.scheme != "https"
        or not origin.hostname
        or origin.username is not None
        or origin.path not in ("", "/")
        or origin.query
        or origin.fragment
    ):
        raise ValueError("RENDER_EXTERNAL_URL uchun HTTPS manzil kerak")
    url = public_url.rstrip("/") + HOOK_PATH
    # Keep the secret stable when an incoming update wakes a sleeping instance.
    secret = hmac.digest(bot.token.encode(), b"geokadastr/webhook/v1", "sha256").hex()
    completed = OrderedDict()
    processing = set()

    @asynccontextmanager
    async def lifespan(app):
        async with bot.context():
            database.init_db()
            # Mounted FastAPI applications do not run their own lifespan.
            game_db.init_db()
            await dispatcher.emit_startup(bot=bot)
            try:
                current = await bot.get_webhook_info()
                if current.url and current.url != url:
                    raise RuntimeError(
                        "Bu botning webhook manzili boshqa xizmatga ulangan"
                    )
                registered = await bot.set_webhook(
                    url=url,
                    secret_token=secret,
                    allowed_updates=dispatcher.resolve_used_update_types(),
                    max_connections=4,
                    drop_pending_updates=False,
                )
                if not registered:
                    raise RuntimeError("Telegram webhook sozlanmadi")
                yield
            except TelegramUnauthorizedError:
                raise RuntimeError("Telegram BOT_TOKEN qiymatini rad etdi") from None
            except TelegramAPIError as exc:
                raise RuntimeError(
                    f"Telegram webhook xatosi ({type(exc).__name__})"
                ) from None
            finally:
                # Telegram must still be able to wake the service after shutdown.
                await dispatcher.emit_shutdown(bot=bot)

    app = FastAPI(lifespan=lifespan, openapi_url=None)

    @app.api_route("/", methods=["GET", "HEAD"])
    @app.api_route("/healthz", methods=["GET", "HEAD"])
    async def health():
        return {"ok": True}

    @app.post(HOOK_PATH)
    async def telegram(request: Request):
        header = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
        if not hmac.compare_digest(header.encode(), secret.encode()):
            raise HTTPException(403)
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > MAX_UPDATE_BYTES:
                raise HTTPException(413)
            body.extend(chunk)
        try:
            update = Update.model_validate_json(body, context={"bot": bot})
        except ValidationError:
            raise HTTPException(400) from None

        # Telegram retries on timeouts. Don't process a slow request twice.
        key = update.update_id
        if key in completed:
            return Response(status_code=200)
        if key in processing:
            raise HTTPException(503)
        processing.add(key)
        try:
            await dispatcher.feed_update(bot, update)
            completed[key] = None
            if len(completed) > 2048:
                completed.popitem(last=False)
        finally:
            processing.remove(key)
        return Response(status_code=200)

    app.mount("/", game_app)
    return app
