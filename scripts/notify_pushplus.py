#!/usr/bin/env python3
"""
Send AZhong's Daily 5-Minute Brief to WeChat via PushPlus (zero third-party deps).
Reads daily/data/latest.json and posts a clean Markdown card to https://www.pushplus.plus/send.
Skips gracefully if PUSHPLUS_TOKEN is not set.
"""

import datetime
import html
import json
import os
import re
import sys
import urllib.request

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LATEST_PATH = os.path.join(ROOT_DIR, "daily", "data", "latest.json")
PUSHPLUS_URL = "https://www.pushplus.plus/send"
TZ_CN = datetime.timezone(datetime.timedelta(hours=8))


def plain(s):
    s = html.unescape(str(s or ""))
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def build_message(data):
    date_str = data.get("date") or datetime.datetime.now(TZ_CN).strftime("%Y-%m-%d")
    mmdd = date_str[5:] if len(date_str) >= 10 else date_str
    items = data.get("items") or []
    ed = data.get("editorial") or {}
    top3 = ed.get("top3") or []
    bonus = ed.get("ielts_bonus") or {}

    title = f"阿中每日专报（{mmdd} · {len(items)}条）"
    lines = []

    tldr = (ed.get("tldr") or "").strip()
    if tldr:
        lines.append(f"> {tldr}")
        lines.append("")

    if top3:
        lines.append("### 一、今日 Top 3 头条")
        for idx, c in enumerate(top3[:3], 1):
            t = c.get("title", "").strip()
            u = c.get("url", "").strip()
            cat = c.get("cat", "精选")
            what = plain(c.get("what", ""))
            why = plain(c.get("why", ""))
            head = f"[{t}]({u})" if u else t
            lines.append(f"**{idx}. [{cat}] {head}**")
            if what:
                lines.append(f"- 发生了什么：{what}")
            if why:
                lines.append(f"- 为什么重要：{why}")
            lines.append("")

    # Fun video / light-watch picks
    fun_items = [it for it in items if it.get("cat") == "fun"][:2]
    if fun_items:
        lines.append("### 二、今日摸鱼下饭新片（官英正片）")
        for it in fun_items:
            lines.append(f"- [{it.get('source', '视频')}] [{it.get('title', '')}]({it.get('url', '')})")
        lines.append("")

    # 1-min Law & Econ bonus (no vocab drill)
    quote = (bonus.get("quote") or bonus.get("sentence") or "").strip()
    takeaway = (bonus.get("takeaway") or "").strip()
    if quote or takeaway:
        lines.append(f"### 三、1 分钟法经彩蛋 · {bonus.get('topic', 'Law & Economics')}")
        if quote:
            lines.append(f"> “{quote}”")
        if takeaway:
            lines.append(takeaway)
        lines.append("")

    # Silent calendar reminder only during Mar-Apr 2027 (Mondays)
    now = datetime.datetime.now(TZ_CN)
    if now.year == 2027 and now.month in (3, 4) and now.weekday() == 0:
        lines.append("---")
        lines.append("📅 **2027.03–04 窗口提醒**：记得备妥英文听力学/人工耳蜗证明，提前联系考点申请 IELTS Special Arrangements。")
        lines.append("")

    lines.append("---")
    lines.append(
        "🔗 [打开完整网页日报](https://mystrey.github.io/study-hub/daily/) ｜ "
        "[21 项摸鱼与法经清单](https://mystrey.github.io/study-hub/#law-econ-sec)"
    )

    return title, "\n".join(lines).strip()


def send_pushplus(token, title, content):
    payload = json.dumps(
        {
            "token": token,
            "title": title,
            "content": content,
            "template": "markdown",
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        PUSHPLUS_URL,
        data=payload,
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
        return resp.status, json.loads(raw)


def main():
    dry_run = "--dry-run" in sys.argv
    if not os.path.exists(LATEST_PATH):
        print(f"[SKIP] {LATEST_PATH} not found.")
        return 0

    with open(LATEST_PATH, encoding="utf-8") as f:
        data = json.load(f)

    title, content = build_message(data)

    if dry_run:
        print(f"[DRY-RUN] title={title} | len={len(content)}")
        print("--- CONTENT PREVIEW ---")
        print(content)
        return 0

    token = os.environ.get("PUSHPLUS_TOKEN", "").strip()
    if not token:
        print("[SKIP] PUSHPLUS_TOKEN not configured; skipping WeChat push.")
        return 0

    status, res = send_pushplus(token, title, content)
    code = res.get("code")
    msg = res.get("msg")
    print(f"[PUSHPLUS] http={status} code={code} msg={msg}")
    return 0 if code == 200 else 1


if __name__ == "__main__":
    sys.exit(main())
