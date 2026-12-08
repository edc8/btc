#!/usr/bin/env python3
"""
ViaBTC Observer Dashboard Fetcher
自动抓取 ViaBTC 观察者面板数据并生成单页 HTML
"""

import json
import os
import sys
from datetime import datetime, timezone, timedelta
from typing import Any, Dict, List, Optional
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError

# ==================== 配置 ====================
ACCESS_KEY = os.environ.get(
    "VIABTC_ACCESS_KEY",
    "3654e8a710d93bc51f05876033de7fa5"
)
BASE_URL = "https://www.viabtc.com"
COIN = "BTC"
OUTPUT_DIR = os.environ.get("OUTPUT_DIR", ".")
OUTPUT_FILE = os.path.join(OUTPUT_DIR, "index.html")
# 用于把 API 返回的 USD 粗略换成 CNY（官网前端会实时换算）
USD_CNY = float(os.environ.get("USD_CNY", "7.1"))

# ==================== API 请求 ====================
def api_get(path: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """发起 GET 请求并返回 JSON 数据"""
    if params is None:
        params = {}
    params["access_key"] = ACCESS_KEY
    params = {k: v for k, v in params.items() if v is not None and v != ""}
    query = urlencode(params)
    url = f"{BASE_URL}{path}?{query}"
    req = Request(url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; ViaBTC-Observer/1.0)",
        "Accept": "application/json",
    })
    try:
        with urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            if data.get("code") != 0:
                raise RuntimeError(f"API error: {data.get('message', 'unknown')}")
            return data.get("data", {})
    except HTTPError as e:
        raise RuntimeError(f"HTTP {e.code}: {e.reason} for {url}") from e
    except URLError as e:
        raise RuntimeError(f"Network error: {e.reason}") from e


def fetch_all_workers() -> List[Dict[str, Any]]:
    """分页获取全部矿工列表"""
    workers = []
    page = 1
    limit = 100
    while True:
        data = api_get("/res/observer/worker", {
            "sort_by": "hashrate_10min",
            "sort_order": "desc",
            "page": page,
            "limit": limit,
            "is_summary": "false",
            "user_id": "",
            "coin": COIN,
            "group_id": -1,
        })
        batch = data.get("data", [])
        workers.extend(batch)
        if not data.get("has_next") or not batch:
            break
        page += 1
        if page > 50:
            break
    return workers


def fetch_all_profit() -> List[Dict[str, Any]]:
    """分页获取收益概览（按天）"""
    rows = []
    page = 1
    limit = 50
    while True:
        data = api_get("/res/observer/profit/detail", {
            "page": page,
            "limit": limit,
            "user_id": "",
            "utc": "false",
            "coin": COIN,
            "method": "summary",
        })
        batch = data.get("data", []) if isinstance(data, dict) else []
        rows.extend(batch)
        if not data.get("has_next") or not batch:
            break
        page += 1
        if page > 20:
            break
    return rows


def fetch_profit_summary() -> Dict[str, Any]:
    """获取收益汇总数字"""
    try:
        return api_get("/res/observer/profit/BTC/summary/dashboard", {
            "user_id": "",
            "utc": "false",
        })
    except Exception:
        return {}


def ts_to_str(ts: Any) -> str:
    if not ts:
        return "-"
    try:
        ts = int(ts)
        if ts > 1e12:
            ts = ts // 1000
        dt = datetime.fromtimestamp(ts, tz=timezone.utc) + timedelta(hours=8)
        return dt.strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return str(ts)


def status_badge(status: str) -> str:
    mapping = {
        "active": ("活跃", "#22c55e"),
        "unactive": ("离线", "#f59e0b"),
        "invalid": ("无效", "#94a3b8"),
    }
    label, color = mapping.get(status, (status, "#64748b"))
    return f'<span class="badge" style="background:{color}">{label}</span>'


def format_hashrate(raw: Any) -> str:
    """把 H/s 数值格式化成 16.29G / 65.65T 这种显示"""
    try:
        v = float(raw)
    except (TypeError, ValueError):
        return str(raw) if raw is not None else "-"
    if v <= 0:
        return "0"
    units = [
        (1e18, "E"),
        (1e15, "P"),
        (1e12, "T"),
        (1e9, "G"),
        (1e6, "M"),
        (1e3, "K"),
    ]
    for factor, suffix in units:
        if v >= factor:
            num = v / factor
            if num >= 100:
                return f"{num:.0f}{suffix}"
            if num >= 10:
                return f"{num:.1f}{suffix}"
            return f"{num:.2f}{suffix}"
    return f"{v:.2f}"


def fmt_profit(val: Any) -> str:
    """收益数字：去掉无意义的尾零，但保留精度"""
    try:
        s = f"{float(val):.8f}".rstrip("0").rstrip(".")
        return s if s else "0"
    except (TypeError, ValueError):
        return str(val) if val is not None else "0"


def fmt_money(val: Any, decimals: int = 2) -> str:
    try:
        return f"{float(val):.{decimals}f}"
    except (TypeError, ValueError):
        return str(val) if val is not None else "0.00"


# ==================== 数据汇总 ====================
def collect_data() -> Dict[str, Any]:
    print("→ 获取账号信息...")
    info = api_get("/res/observer/info")
    print(f"  账号: {info.get('account')}")

    print("→ 获取首页数据...")
    home = api_get("/res/observer/home", {"user_id": "", "coin": COIN})

    print("→ 获取算力曲线...")
    chart = api_get("/res/observer/hashrate/chart", {
        "user_id": "",
        "coin": COIN,
        "interval": "min",
        "utc": "true",
    })

    print("→ 获取全部矿工...")
    workers = fetch_all_workers()
    print(f"  共 {len(workers)} 台矿工")

    print("→ 获取收益概览（按天）...")
    profit_rows = fetch_all_profit()
    print(f"  共 {len(profit_rows)} 天记录")

    print("→ 获取收益汇总...")
    profit_summary = fetch_profit_summary()

    return {
        "info": info,
        "home": home,
        "chart": chart,
        "workers": workers,
        "profit_rows": profit_rows,
        "profit_summary": profit_summary,
        "fetched_at": datetime.now(timezone.utc).astimezone(
            timezone(timedelta(hours=8))
        ).strftime("%Y-%m-%d %H:%M:%S CST"),
    }


# ==================== HTML 生成 ====================
def generate_html(data: Dict[str, Any]) -> str:
    info = data["info"]
    home = data["home"]
    workers = data["workers"]
    profit_rows = data["profit_rows"]
    summary = data["profit_summary"]
    account = info.get("account", "unknown")
    coin = info.get("coin", COIN)

    status_count = {"active": 0, "unactive": 0, "invalid": 0}
    for w in workers:
        s = w.get("status", "invalid")
        status_count[s] = status_count.get(s, 0) + 1

    # ---- 矿工表格 ----
    worker_rows = []
    for w in workers:
        last_active = ts_to_str(w.get("last_active"))
        worker_rows.append(f"""
        <tr>
          <td>{w.get('name', '-')}</td>
          <td>{status_badge(w.get('status', ''))}</td>
          <td class="num">{w.get('hashrate_10min', '0')}</td>
          <td class="num">{w.get('hashrate_1day', '0')}</td>
          <td class="num">{w.get('reject_rate', '0')}%</td>
          <td>{last_active}</td>
          <td class="num">{w.get('online_time_7d', '0')}</td>
        </tr>""")
    worker_table = "\n".join(worker_rows) if worker_rows else \
        '<tr><td colspan="7" class="empty">暂无矿工数据</td></tr>'

    # ---- 收益概览表格（对齐官网样式）----
    profit_trs = []
    for p in profit_rows:
        hr = format_hashrate(p.get("hashrate"))
        total = fmt_profit(p.get("total_profit"))
        unit = fmt_profit(p.get("unit_output"))
        # API 返回 USD，换算成接近官网的 CNY 显示
        try:
            price_usd = float(p.get("price") or 0)
            price_cny = price_usd * USD_CNY
            money_usd = float(p.get("total_money") or 0)
            # 若 API 给了 total_money 用它，否则用 收益 * 币价
            if money_usd == 0 and float(p.get("total_profit") or 0) > 0:
                money_usd = float(p.get("total_profit")) * price_usd
            money_cny = money_usd * USD_CNY
        except (TypeError, ValueError):
            price_cny, money_cny = 0.0, 0.0

        pps = fmt_profit(p.get("pps_profit"))
        pplns = fmt_profit(p.get("pplns_profit"))
        solo = fmt_profit(p.get("solo_profit"))

        profit_trs.append(f"""
        <tr>
          <td>{p.get('date', '-')}</td>
          <td class="num">{hr}</td>
          <td class="num">{total}</td>
          <td class="num">{unit}</td>
          <td class="num">{fmt_money(price_cny, 2)}</td>
          <td class="num">{fmt_money(money_cny, 2)}</td>
          <td class="num teal">{pps}</td>
          <td class="num teal">{pplns}</td>
          <td class="num">{solo}</td>
        </tr>""")
    profit_table = "\n".join(profit_trs) if profit_trs else \
        '<tr><td colspan="9" class="empty">暂无收益数据</td></tr>'

    # 汇总数字
    profit_yesterday = summary.get("profit_yesterday", home.get("profit_24hour", "0"))
    profit_total = summary.get("profit_total", home.get("profit_total", "0"))
    payment_total = summary.get("payment_total", "-")
    payment_today = summary.get("payment_today", "0")

    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<meta http-equiv="refresh" content="300">
<title>ViaBTC 观察者面板 · {account}</title>
<style>
  :root {{
    --bg: #0f172a;
    --card: #1e293b;
    --border: #334155;
    --text: #e2e8f0;
    --muted: #94a3b8;
    --accent: #3b82f6;
    --teal: #14b8a6;
    --green: #22c55e;
    --orange: #f59e0b;
  }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC",
                 "Microsoft YaHei", sans-serif;
    background: var(--bg);
    color: var(--text);
    line-height: 1.5;
    min-height: 100vh;
  }}
  .container {{ max-width: 1280px; margin: 0 auto; padding: 24px 16px; }}
  header {{
    display: flex; flex-wrap: wrap; align-items: center;
    justify-content: space-between; gap: 12px; margin-bottom: 28px;
  }}
  header h1 {{ font-size: 1.5rem; font-weight: 700; }}
  header .meta {{ color: var(--muted); font-size: 0.875rem; }}
  .badge {{
    display: inline-block; padding: 2px 8px; border-radius: 999px;
    font-size: 0.75rem; font-weight: 600; color: #fff;
  }}
  .grid {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
    gap: 16px; margin-bottom: 24px;
  }}
  .card {{
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 20px;
  }}
  .card h3 {{
    font-size: 0.8rem; font-weight: 500; color: var(--muted);
    text-transform: uppercase; letter-spacing: 0.04em; margin-bottom: 8px;
  }}
  .card .value {{
    font-size: 1.6rem; font-weight: 700; font-variant-numeric: tabular-nums;
  }}
  .card .sub {{ font-size: 0.85rem; color: var(--muted); margin-top: 6px; }}
  .card .sub span {{ color: var(--text); }}
  section {{ margin-bottom: 32px; }}
  section h2 {{
    font-size: 1.1rem; font-weight: 600; margin-bottom: 12px;
    display: flex; align-items: center; gap: 8px;
  }}
  table {{
    width: 100%; border-collapse: collapse; font-size: 0.82rem;
  }}
  th, td {{
    padding: 10px 12px; text-align: left;
    border-bottom: 1px solid var(--border);
    white-space: nowrap;
  }}
  th {{
    background: #0f172a; color: var(--muted); font-weight: 500;
    position: sticky; top: 0; z-index: 1;
  }}
  tr:hover td {{ background: rgba(59, 130, 246, 0.06); }}
  .num {{ font-variant-numeric: tabular-nums; text-align: right; }}
  .teal {{ color: var(--teal); }}
  .empty {{ text-align: center; color: var(--muted); padding: 24px; }}
  .table-wrap {{
    overflow-x: auto; border: 1px solid var(--border);
    border-radius: 12px; background: var(--card);
  }}
  .stats-row {{
    display: flex; flex-wrap: wrap; gap: 12px; margin-bottom: 12px;
  }}
  .stat-pill {{
    background: var(--card); border: 1px solid var(--border);
    border-radius: 8px; padding: 8px 14px; font-size: 0.875rem;
  }}
  .stat-pill strong {{ color: var(--accent); }}
  footer {{
    text-align: center; color: var(--muted); font-size: 0.8rem;
    padding: 24px 0; border-top: 1px solid var(--border); margin-top: 16px;
  }}
  footer a {{ color: var(--accent); text-decoration: none; }}
  .note {{ font-size: 0.75rem; color: var(--muted); margin-top: 8px; }}
  @media (max-width: 640px) {{
    .card .value {{ font-size: 1.3rem; }}
    th, td {{ padding: 8px; font-size: 0.75rem; }}
  }}
</style>
</head>
<body>
<div class="container">
  <header>
    <div>
      <h1>⚡ ViaBTC 观察者 · {account}</h1>
      <div class="meta">币种: {coin} · 更新时间: {data['fetched_at']}</div>
    </div>
    <div class="meta">每 5 分钟自动刷新</div>
  </header>

  <!-- 核心指标 -->
  <div class="grid">
    <div class="card">
      <h3>昨日 / 近24h 收益</h3>
      <div class="value">{fmt_profit(profit_yesterday)} <small style="font-size:0.85rem">{coin}</small></div>
      <div class="sub">总收益 <span>{fmt_profit(profit_total)} {coin}</span></div>
    </div>
    <div class="card">
      <h3>账户余额</h3>
      <div class="value">{home.get('account_balance', '0')} <small style="font-size:0.85rem">{coin}</small></div>
      <div class="sub">累计已支付 <span>{fmt_profit(payment_total)} {coin}</span></div>
    </div>
    <div class="card">
      <h3>10 分钟平均算力</h3>
      <div class="value">{home.get('hashrate_10min', '0')} <small style="font-size:0.85rem">{home.get('hash_unit', 'TH/s')}</small></div>
      <div class="sub">1h: <span>{home.get('hashrate_1hour', '0')}</span> · 1d: <span>{home.get('hashrate_1day', '0')}</span></div>
    </div>
    <div class="card">
      <h3>矿工状态</h3>
      <div class="value">{len(workers)} <small style="font-size:0.85rem">台</small></div>
      <div class="sub">
        <span style="color:var(--green)">活跃 {status_count.get('active', 0)}</span> ·
        <span style="color:var(--orange)">离线 {status_count.get('unactive', 0)}</span> ·
        <span style="color:var(--muted)">无效 {status_count.get('invalid', 0)}</span>
      </div>
    </div>
  </div>

  <!-- 收益概览（对齐官网表格） -->
  <section>
    <h2>📊 收益概览 <span class="badge" style="background:var(--accent)">{len(profit_rows)} 天</span></h2>
    <div class="table-wrap">
      <table>
        <thead>
          <tr>
            <th>日期</th>
            <th class="num">算力</th>
            <th class="num">总收益</th>
            <th class="num">单位收益(TH/s)</th>
            <th class="num">币价(CNY)</th>
            <th class="num">总收益(CNY)</th>
            <th class="num">PPS收益</th>
            <th class="num">PPLNS收益</th>
            <th class="num">SOLO收益</th>
          </tr>
        </thead>
        <tbody>
          {profit_table}
        </tbody>
      </table>
    </div>
    <p class="note">币价/总收益(CNY) 由 API 返回的 USD 按汇率 ≈{USD_CNY} 换算，与官网实时汇率可能略有差异。</p>
  </section>

  <!-- 矿工列表 -->
  <section>
    <h2>🖥️ 矿工列表 <span class="badge" style="background:var(--accent)">{len(workers)}</span></h2>
    <div class="stats-row">
      <div class="stat-pill">活跃 <strong>{status_count.get('active', 0)}</strong></div>
      <div class="stat-pill">离线 <strong>{status_count.get('unactive', 0)}</strong></div>
      <div class="stat-pill">无效 <strong>{status_count.get('invalid', 0)}</strong></div>
    </div>
    <div class="table-wrap">
      <table>
        <thead>
          <tr>
            <th>矿工名</th>
            <th>状态</th>
            <th class="num">10分钟算力</th>
            <th class="num">1天算力</th>
            <th class="num">拒绝率</th>
            <th>最后活跃</th>
            <th class="num">7天在线(h)</th>
          </tr>
        </thead>
        <tbody>
          {worker_table}
        </tbody>
      </table>
    </div>
  </section>

  <footer>
    数据来源: <a href="https://www.viabtc.com/zh-hans/observer/dashboard?access_key={ACCESS_KEY}" target="_blank" rel="noopener">ViaBTC 观察者面板</a>
    · 由 GitHub Actions 自动更新
    · 本页面仅用于个人监控
  </footer>
</div>
</body>
</html>"""
    return html


def main():
    print("=" * 50)
    print("ViaBTC Observer Dashboard Fetcher")
    print("=" * 50)
    try:
        data = collect_data()
        html = generate_html(data)
        os.makedirs(OUTPUT_DIR, exist_ok=True)
        with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
            f.write(html)
        print(f"\n✓ 已生成: {OUTPUT_FILE}")
        print(f"  账号: {data['info'].get('account')}")
        print(f"  矿工数: {len(data['workers'])}")
        print(f"  收益天数: {len(data['profit_rows'])}")
        print(f"  更新时间: {data['fetched_at']}")
        return 0
    except Exception as e:
        print(f"\n✗ 错误: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
