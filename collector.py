import asyncio
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode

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

def profit_page_url(observer_url: str) -> str:
    """Build the Observer profit page URL while retaining the private access key."""
    p = urlsplit(observer_url)
    path = p.path.rstrip("/")
    if "/observer/" in path:
        path = path[:path.index("/observer/")] + "/observer/profit"
    elif path.endswith("/observer"):
        path += "/profit"
    else:
        # Keep the site's language prefix when present.
        match = re.match(r"^(.*?)/(zh-hans|zh-hant|en|ru|es|tr|vi|fa)(?:/.*)?$", path)
        prefix = f"/{match.group(2)}" if match else ""
        path = prefix + "/observer/profit"
    return urlunsplit((p.scheme, p.netloc, path, p.query, ""))

async def read_page_tables(page):
    """Read actual HTML table headers and rows; do not invent missing values."""
    try:
        return await page.locator("table").evaluate_all("""
          tables => tables.map(table => ({
            headers: Array.from(table.querySelectorAll('thead tr:last-child th'))
              .map(cell => (cell.innerText || '').trim()),
            rows: Array.from(table.querySelectorAll('tbody tr'))
              .map(row => Array.from(row.querySelectorAll('th,td'))
                .map(cell => (cell.innerText || '').trim()))
              .filter(row => row.length)
          })).filter(table => table.rows.length)
        """)
    except Exception:
        return []

async def main():
    observer_url = os.environ.get("VIABTC_OBSERVER_URL", "").strip()
    if not observer_url:
        raise SystemExit("Missing environment secret: VIABTC_OBSERVER_URL")

    captured = []
    page_errors = []
    console_errors = []
    page_snapshots = {}
    pending_tasks = set()

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(viewport={"width": 1440, "height": 1100})
        page = await context.new_page()
        current_section = {"name": "overview"}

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
                        "section": current_section["name"],
                        "url": safe_url(response.url),
                        "status": response.status,
                        "content_type": ctype,
                        "data": parsed
                    })
            except Exception:
                pass

        def schedule_response(response):
            task = asyncio.create_task(on_response(response))
            pending_tasks.add(task)
            task.add_done_callback(pending_tasks.discard)

        page.on("response", schedule_response)

        async def visit(name, url, wait_ms):
            current_section["name"] = name
            nav_error = None
            try:
                await page.goto(url, wait_until="domcontentloaded", timeout=60000)
                await page.wait_for_timeout(wait_ms)
            except Exception as exc:
                # Do not place the credential-bearing URL in the public JSON/log.
                message = str(exc)
                if observer_url:
                    message = message.replace(observer_url, safe_url(observer_url))
                nav_error = message[:800]
                try:
                    await page.wait_for_timeout(3000)
                except Exception:
                    pass

            try:
                title = await page.title()
            except Exception:
                title = ""
            try:
                visible_text = (await page.locator("body").inner_text(timeout=10000))[:30000]
            except Exception:
                visible_text = ""
            try:
                final_url = safe_url(page.url)
            except Exception:
                final_url = ""
            tables = await read_page_tables(page)
            page_snapshots[name] = {
                "page_title": title,
                "page_url": final_url,
                "navigation_error": nav_error,
                "visible_text": visible_text,
                "tables": tables
            }

        # Keep the original account overview collection.
        await visit("overview", observer_url, 18000)

        # Visit the actual daily-profit overview page with the same Observer access key.
        await visit("profit", profit_page_url(observer_url), 22000)

        await page.wait_for_timeout(1500)
        if pending_tasks:
            await asyncio.gather(*list(pending_tasks), return_exceptions=True)
        await browser.close()

    overview = page_snapshots.get("overview", {})
    profit = page_snapshots.get("profit", {})
    payload = {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "page_title": overview.get("page_title", ""),
        "page_url": overview.get("page_url", ""),
        "navigation_error": overview.get("navigation_error"),
        "visible_text": overview.get("visible_text", ""),
        "profit_page": profit,
        "responses": captured[:150],
        "page_errors": page_errors[:20],
        "console_errors": console_errors[:20],
    }
    (OUT / "data.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    table_rows = sum(len(t.get("rows", [])) for t in profit.get("tables", []))
    print(
        f"Captured {len(captured)} JSON/XHR/fetch responses; "
        f"profit tables={len(profit.get('tables', []))}; "
        f"profit table rows={table_rows}"
    )
    if not profit.get("tables") and not captured:
        print("WARNING: No structured profit data captured. Check the Actions log and profit_page.visible_text in data.json.")

if __name__ == "__main__":
    asyncio.run(main())
