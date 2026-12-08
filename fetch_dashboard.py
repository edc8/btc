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
OUTPUT_DIR = os.environ.get("OUTPUT_DIR", "docs")
OUTPUT_FILE = os.path.join(OUTPUT_DIR, "index.html")

# ==================== API 请求 ====================
def api_get(path: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """发起 GET 请求并返回 JSON 数据"""
    if params is None:
        params = {}
    params["access_key"] = ACCESS_KEY
    # 清理空值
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
        if page > 50:  # 安全上限
            break
    return workers


def fetch_profit_detail(limit: int = 50) -> List[Dict[str, Any]]:
    """获取收益明细"""
    try:
        data = api_get("/res/observer/profit/detail", {
            "page": 1,
            "limit": limit,
            "user_id": "",
            "utc": "false",
            "coin": COIN,
            "method": "summary",
        })
        return data.get("data", []) if isinstance(data, dict) else []
    except Exception:
        return []


def fetch_profit_summary() -> Dict[str, Any]:
    """获取收益摘要"""
    try:
        return api_get("/res/observer/profit/BTC/summary/dashboard", {
            "user_id": "",
            "utc": "false",
        })
    except Exception:
        return {}


def ts_to_str(ts: Any) -> str:
    """时间戳转可读字符串（北京时间）"""
    if not ts:
        return "-"
    try:
        ts = int(ts)
        if ts > 1e12:  # 毫秒
            ts = ts // 1000
        dt = datetime.fromtimestamp(ts, tz=timezone.utc) + timedelta(hours=8)
        return dt.strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return str(ts)


def status_badge(status: str) -> str:
    """状态转 badge HTML"""
    mapping = {
        "active": ("活跃", "#22c55e"),
        "unactive": ("离线", "#f59e0b"),
        "invalid": ("无效", "#94a3b8"),
    }
    label, color = mapping.get(status, (status, "#64748b"))
    return f'<span class="badge" style="background:{color}">{label}</span>'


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

    print("→ 获取收益数据...")
    profit_summary = fetch_profit_summary()
    profit_detail = fetch_profit_detail(30)

    return {
        "info": info,
        "home": home,
        "chart": chart,
        "workers": workers,
        "profit_summary": profit_summary,
        "profit_detail": profit_detail,
        "fetched_at": datetime.now(timezone.utc).astimezone(
            timezone(timedelta(hours=8))
        ).strftime("%Y-%m-%d %H:%M:%S CST"),
    }


# ==================== HTML 生成 ====================
def generate_html(data: Dict[str, Any]) -> str:
    info = data["info"]
    home = data["home"]
    workers = data["workers"]
    profit_detail = data["profit_detail"]
    account = info.get("account", "unknown")
    coin = info.get("coin", COIN)

    # 矿工统计
    status_count = {"active": 0, "unactive": 0, "invalid": 0}
    for w in workers:
        s = w.get("status", "invalid")
        status_count[s] = status_count.get(s, 0) + 1

    # 矿工表格行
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

    # 收益明细
    profit_rows = []
    for p in profit_detail:
        # 兼容不同字段名
        date = p.get("date") or p.get("day") or p.get("time") or "-"
        amount = p.get("profit") or p.get("amount") or p.get("reward") or "0"
        hashrate = p.get("hashrate") or p.get("avg_hashrate") or "-"
        profit_rows.append(f"""
        <tr>
          <td>{date}</td>
          <td class="num">{amount}</td>
          <td class="num">{hashrate}</td>
        </tr>""")
    profit_table = "\n".join(profit_rows) if profit_rows else \
        '<tr><td colspan="3" class="empty">暂无收益明细</td></tr>'

    # 算力曲线数据（用于简单展示）
    hashrate_list = data["chart"].get("hashrate", [])
    max_hr = max(hashrate_list) if hashrate_list else 0
    chart_points = ",".join(str(round(h, 4)) for h in hashrate_list[-48:])  # 最近48点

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
    --green: #22c55e;
    --orange: #f59e0b;
    --red: #ef4444;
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
  .container {{ max-width: 1200px; margin: 0 auto; padding: 24px 16px; }}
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
    grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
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
    font-size: 1.75rem; font-weight: 700; font-variant-numeric: tabular-nums;
  }}
  .card .sub {{ font-size: 0.85rem; color: var(--muted); margin-top: 6px; }}
  .card .sub span {{ color: var(--text); }}
  section {{ margin-bottom: 32px; }}
  section h2 {{
    font-size: 1.1rem; font-weight: 600; margin-bottom: 12px;
    display: flex; align-items: center; gap: 8px;
  }}
  table {{
    width: 100%; border-collapse: collapse; font-size: 0.875rem;
  }}
  th, td {{
    padding: 10px 12px; text-align: left;
    border-bottom: 1px solid var(--border);
  }}
  th {{
    background: #0f172a; color: var(--muted); font-weight: 500;
    position: sticky; top: 0; z-index: 1;
  }}
  tr:hover td {{ background: rgba(59, 130, 246, 0.06); }}
  .num {{ font-variant-numeric: tabular-nums; text-align: right; }}
  .empty {{ text-align: center; color: var(--muted); padding: 24px; }}
  .table-wrap {{
    overflow-x: auto; border: 1px solid var(--border);
    border-radius: 12px; background: var(--card);
  }}
  .stats-row {{
    display: flex; flex-wrap: wrap; gap: 16px; margin-bottom: 12px;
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
  @media (max-width: 640px) {{
    .card .value {{ font-size: 1.4rem; }}
    th, td {{ padding: 8px; font-size: 0.8rem; }}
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
      <h3>近 24 小时收益</h3>
      <div class="value">{home.get('profit_24hour', '0')} <small style="font-size:0.9rem">{coin}</small></div>
      <div class="sub">总收益 <span>{home.get('profit_total', '0')} {coin}</span></div>
    </div>
    <div class="card">
      <h3>账户余额</h3>
      <div class="value">{home.get('account_balance', '0')} <small style="font-size:0.9rem">{coin}</small></div>
      <div class="sub">目标 24h <span>{home.get('target_24hour', '0')} {coin}</span></div>
    </div>
    <div class="card">
      <h3>10 分钟平均算力</h3>
      <div class="value">{home.get('hashrate_10min', '0')} <small style="font-size:0.9rem">{home.get('hash_unit', 'TH/s')}</small></div>
      <div class="sub">1h: <span>{home.get('hashrate_1hour', '0')}</span> · 1d: <span>{home.get('hashrate_1day', '0')}</span></div>
    </div>
    <div class="card">
      <h3>矿工状态</h3>
      <div class="value">{len(workers)} <small style="font-size:0.9rem">台</small></div>
      <div class="sub">
        <span style="color:var(--green)">活跃 {status_count.get('active', 0)}</span> ·
        <span style="color:var(--orange)">离线 {status_count.get('unactive', 0)}</span> ·
        <span style="color:var(--muted)">无效 {status_count.get('invalid', 0)}</span>
      </div>
    </div>
  </div>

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

  <!-- 收益明细 -->
  <section>
    <h2>💰 近期收益明细</h2>
    <div class="table-wrap">
      <table>
        <thead>
          <tr>
            <th>日期</th>
            <th class="num">收益 ({coin})</th>
            <th class="num">算力</th>
          </tr>
        </thead>
        <tbody>
          {profit_table}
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
        print(f"  更新时间: {data['fetched_at']}")
        return 0
    except Exception as e:
        print(f"\n✗ 错误: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
