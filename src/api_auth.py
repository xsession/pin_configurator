# SPDX-License-Identifier: Apache-2.0
"""Optional access token for the headless server.

The API can write files anywhere the server process can, so a server that
listens on a network interface must not be open to everyone who can reach it.
When ``PIN_CONFIGURATOR_API_TOKEN`` is set, every request except
``/api/health`` needs the token, given in one of these ways:

- ``Authorization: Bearer <token>`` (scripts, CI);
- the ``pin_configurator_token`` cookie, which the sign-in page sets, so the
  browser UI keeps working without any change to its requests.

Without a token nothing changes: the desktop app and ``run.py`` on
127.0.0.1 behave as before.
"""

from __future__ import annotations

import hmac
import html

from flask import Flask, Response, jsonify, redirect, request

COOKIE_NAME = "pin_configurator_token"
LOGIN_PATH = "/auth/login"
OPEN_PATHS = {"/api/health", LOGIN_PATH}

_LOGIN_PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Pin Configurator: sign in</title>
<style>
body{{font-family:system-ui,sans-serif;background:#1e1e2e;color:#cdd6f4;display:grid;place-items:center;height:100vh;margin:0}}
form{{background:#252538;border:1px solid #45475a;border-radius:8px;padding:24px;width:min(360px,90vw)}}
h1{{font-size:18px;margin:0 0 12px}} p{{font-size:13px;color:#a6adc8}}
input{{width:100%;box-sizing:border-box;padding:8px;margin:8px 0 12px;background:#1e1e2e;color:#cdd6f4;border:1px solid #45475a;border-radius:6px}}
button{{padding:8px 16px;background:#89b4fa;color:#1e1e2e;border:0;border-radius:6px;font-weight:600;cursor:pointer}}
.err{{color:#f38ba8}}
</style></head><body>
<form method="post" action="{action}">
<h1>Zephyr Pin Configurator</h1>
<p>This server needs an access token. Find it in the server's settings
(<code>PIN_CONFIGURATOR_API_TOKEN</code>).</p>
{error}
<label for="token">Access token</label>
<input id="token" name="token" type="password" autocomplete="current-password" autofocus required>
<input type="hidden" name="next" value="{next}">
<button type="submit">Sign in</button>
</form></body></html>
"""


def _matches(candidate: str | None, token: str) -> bool:
    return bool(candidate) and hmac.compare_digest(candidate.encode(), token.encode())


def _safe_next(target: str | None) -> str:
    # Only same-site paths: never redirect to another host after sign-in.
    if not target or not target.startswith("/") or target.startswith("//"):
        return "/"
    return target


def _login_page(next_path: str, error: str = "", status: int = 401) -> Response:
    body = _LOGIN_PAGE.format(
        action=LOGIN_PATH,
        next=html.escape(_safe_next(next_path), quote=True),
        error=f'<p class="err">{html.escape(error)}</p>' if error else "",
    )
    return Response(body, status=status, mimetype="text/html")


def install_token_auth(app: Flask, token: str | None) -> None:
    """Require ``token`` on every request but the health check, if it is set."""
    token = (token or "").strip()
    app.config["PIN_CONFIGURATOR_AUTH"] = bool(token)
    if not token:
        return

    @app.route(LOGIN_PATH, methods=["GET", "POST"])
    def _token_login():
        next_path = _safe_next(request.values.get("next"))
        if request.method == "GET":
            return _login_page(next_path, status=200)
        if not _matches(request.form.get("token"), token):
            return _login_page(next_path, "That token is not correct.")
        response = redirect(next_path, code=303)
        response.set_cookie(
            COOKIE_NAME,
            token,
            httponly=True,
            samesite="Strict",
            secure=request.is_secure,
            max_age=60 * 60 * 24 * 30,
        )
        return response

    @app.before_request
    def _require_token():
        if request.path in OPEN_PATHS:
            return None
        header = request.headers.get("Authorization", "")
        if header.startswith("Bearer ") and _matches(header[7:].strip(), token):
            return None
        if _matches(request.cookies.get(COOKIE_NAME), token):
            return None
        if request.path.startswith("/api/"):
            return jsonify({"error": "An access token is required."}), 401
        return _login_page(request.full_path.rstrip("?"))
