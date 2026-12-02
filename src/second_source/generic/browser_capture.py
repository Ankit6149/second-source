"""L2 interactive browser sign-in capture.

Opens a real browser at the target's sign-in page and lets the user
authenticate personally — passwords, MFA, CAPTCHA, and consent are
always performed by the human, never automated or bypassed. Once the
user confirms, the resulting session cookies (and optionally one
named localStorage token) are exported into the local vault under a
reference name; investigations then use ``session_ref`` and never see
the secret values outside the in-memory session driver.

Requires the optional ``browser`` extra (Playwright). A system
browser channel (Edge/Chrome) is preferred so no browser download is
needed.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable
from urllib.parse import urlsplit

from .vault import Vault


class BrowserCaptureError(RuntimeError):
    pass


def _launch(playwright: Any, channel: str | None, headless: bool):
    attempted: list[str] = []
    last_err: Exception | None = None
    for candidate in dict.fromkeys([channel, "chrome", "msedge", None]):
        if candidate != channel and candidate is not None and channel \
                and candidate != channel:
            pass  # fallbacks still tried below in order
        attempted.append(candidate or "bundled-chromium")
        try:
            kwargs: dict[str, Any] = {"headless": headless}
            if candidate:
                kwargs["channel"] = candidate
            return playwright.chromium.launch(**kwargs)
        except Exception as err:  # channel missing / not installed
            last_err = err
    raise BrowserCaptureError(
        f"could not launch a browser (tried {', '.join(attempted)}): "
        f"{last_err}") from last_err


def capture_session(url: str, ref: str, *, vault: Vault | None = None,
                    headless: bool = False, channel: str | None = "msedge",
                    token_storage_key: str | None = None,
                    interact: Callable[[Any], None] | None = None,
                    ) -> dict[str, Any]:
    """Capture a signed-in browser session into the vault under ``ref``.

    ``interact(page)`` performs the sign-in (tests and scripted
    callers); when omitted, a headed browser waits for the user to
    sign in and press Enter in the terminal.
    """
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise BrowserCaptureError("capture URL must be an http(s) URL")
    if interact is None and headless:
        raise BrowserCaptureError(
            "headless capture requires an interact callback; interactive "
            "sign-in needs a headed browser")
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as err:
        raise BrowserCaptureError(
            "Playwright is not installed; install the browser extra "
            "(pip install 'second-source[browser]' or playwright)"
        ) from err
    vault = vault or Vault()
    host = parts.hostname.lower()
    with sync_playwright() as playwright:
        browser = _launch(playwright, channel, headless)
        try:
            context = browser.new_context()
            page = context.new_page()
            page.goto(url)
            if interact is not None:
                interact(page)
            else:
                print("Sign in in the opened browser window "
                      "(complete MFA/CAPTCHA yourself).")
                input("Press Enter here once you are signed in... ")
            storage = context.storage_state()
            token = None
            if token_storage_key:
                try:
                    token = page.evaluate(
                        "(k) => window.localStorage.getItem(k)",
                        token_storage_key)
                except Exception:
                    token = None
        finally:
            browser.close()
    cookies: dict[str, str] = {}
    for cookie in storage.get("cookies", []):
        domain = str(cookie.get("domain", "")).lstrip(".").lower()
        if domain and (host == domain or host.endswith("." + domain)):
            cookies[str(cookie["name"])] = str(cookie["value"])
    if not cookies and not token:
        raise BrowserCaptureError(
            "no session cookies or token were captured; sign-in may not "
            "have completed")
    payload: dict[str, Any] = {
        "cookies": cookies,
        "captured_from": f"{parts.scheme}://{parts.netloc}",
        "captured_at": datetime.now(timezone.utc).isoformat(),
    }
    if token:
        payload["token"] = token
    vault.put(ref, payload)
    return {
        "ref": ref,
        "cookie_names": sorted(cookies),
        "token_captured": bool(token),
        "protection": vault.protection,
        "captured_from": payload["captured_from"],
    }
