import asyncio
import json
import os
import re
from datetime import datetime, timezone
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode
from pathlib import Path

from playwright.async_api import async_playwright

OUT = Path("site")
OUT.mkdir(exist_ok=True)

SENSITIVE_QUERY_KEYS = {"access_key", "api_key", "token", "signature", "secret", "auth"}

def safe_url(url: str) -> str:
    """Keep endpoint path for diagnostics, but never publish credential query values."""
    try:
        p = urlsplit(url)
        query = [(k, "***" if k.lower() in SENSITIVE_QUERY_KEYS else v)
                 for k, v in parse_qsl(p.query, keep_blank_values=True)]
        return urlunsplit((p.scheme, p.netloc, p.path, urlencode(query), ""))
    except Exception:
        return "[URL hidden]"

def walk_scalars(obj, prefix=""):
    found = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            key = f"{prefix}.{k}" if prefix else str(k)
            if isinstance(v, (dict, list)):
                found.extend(walk_scalars(v, key))
            else:
                found.append({"key": key, "value": v})
    elif isinstance(obj, list):
        for i, v in enumerate(obj[:100]):
            found.extend(walk_scalars(v, f"{prefix}[{i}]"))
    return found

async def main():
    observer_url = os.environ.get("VIABTC_OBSERVER_URL", "").strip()
    if not observer_url:
        raise SystemExit("Missing environment secret: VIABTC_OBSERVER_URL")

    captured = []
    page_errors = []
    console_errors = []
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page(viewport={"width": 1440, "height": 1000})
        page.on("pageerror", lambda exc: page_errors.append(str(exc)[:500]))
        page.on("console", lambda msg: console_errors.append(msg.text[:500]) if msg.type == "error" else None)

        async def on_response(response):
            try:
                ctype = (response.headers.get("content-type") or "").lower()
                req_type = response.request.resource_type
                if "json" in ctype or req_type in ("xhr", "fetch"):
                    body = await response.text()
                    if len(body) > 1_500_000:
                        body = body[:1_500_000]
                    try:
                        parsed = json.loads(body)
                    except Exception:
                        parsed = {"_non_json_response": body[:5000]}
                    captured.append({
                        "url": safe_url(response.url),
                        "status": response.status,
                        "content_type": ctype,
                        "data": parsed
                    })
            except Exception:
                pass

        page.on("response", lambda response: asyncio.create_task(on_response(response)))
        nav_error = None
        try:
            await page.goto(observer_url, wait_until="domcontentloaded", timeout=60000)
            await page.wait_for_timeout(25000)
        except Exception as exc:
            nav_error = str(exc)[:1000]
            try:
                await page.wait_for_timeout(5000)
            except Exception:
                pass

        try:
            title = await page.title()
        except Exception:
            title = ""
        try:
            visible_text = await page.locator("body").inner_text(timeout=10000)
            visible_text = visible_text[:20000]
        except Exception:
            visible_text = ""
        try:
            final_url = safe_url(page.url)
        except Exception:
            final_url = ""
        await page.wait_for_timeout(1500)
        await browser.close()

    payload = {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "page_title": title,
        "page_url": final_url,
        "navigation_error": nav_error,
        "visible_text": visible_text,
        "responses": captured[:100],
        "page_errors": page_errors[:20],
        "console_errors": console_errors[:20],
    }
    (OUT / "data.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Captured {len(captured)} JSON/XHR/fetch responses; visible text length={len(visible_text)}")
    if not captured and not visible_text:
        print("WARNING: No page data captured. Check the Actions log; the site may block automated browser access.")

if __name__ == "__main__":
    asyncio.run(main())
