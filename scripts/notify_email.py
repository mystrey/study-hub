#!/usr/bin/env python3
"""
Send AZhong's Daily 5-Minute Brief to QQ Mail (triggers official WeChat 'QQ邮箱提醒').
Zero third-party dependencies: uses Python stdlib smtplib (smtp.qq.com:465 SSL).
Skips gracefully if QQ_EMAIL or QQ_SMTP_PASS is not configured.
"""

import datetime
import html
import json
import os
import re
import smtplib
import sys
from email.message import EmailMessage

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LATEST_PATH = os.path.join(ROOT_DIR, "daily", "data", "latest.json")
TZ_CN = datetime.timezone(datetime.timedelta(hours=8))


def plain(s):
    s = html.unescape(str(s or ""))
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def esc(s):
    return html.escape(plain(s), quote=True)


def build_email_parts(data):
    date_str = data.get("date") or datetime.datetime.now(TZ_CN).strftime("%Y-%m-%d")
    mmdd = date_str[5:] if len(date_str) >= 10 else date_str
    items = data.get("items") or []
    ed = data.get("editorial") or {}
    top3 = ed.get("top3") or []
    bonus = ed.get("ielts_bonus") or {}
    sentinel_items = [it for it in items if it.get("cat") == "sentinel"][:4]
    fun_items = [it for it in items if it.get("cat") == "fun"][:2]

    subject = f"阿中每日专报（{mmdd} · {len(items)}条）"
    tldr = plain(ed.get("tldr", ""))
    quote = plain(bonus.get("quote") or bonus.get("sentence") or "")
    takeaway = plain(bonus.get("takeaway", ""))

    now = datetime.datetime.now(TZ_CN)
    show_ielts = now.year == 2027 and now.month in (3, 4) and now.weekday() == 0

    # --- Plain text fallback ---
    txt = [subject, ""]
    if tldr:
        txt += [tldr, ""]
    if sentinel_items:
        txt.append("零、高信噪比观察哨（监管落地 / 真实JD / XBI资本周期 / AI替代边界）")
        for it in sentinel_items:
            txt.append(f"- {plain(it.get('title', ''))} ({it.get('url', '')})")
        txt.append("")
    if top3:
        txt.append("一、今日 Top 3 头条")
        for idx, c in enumerate(top3[:3], 1):
            txt.append(f"{idx}. [{plain(c.get('cat', '精选'))}] {plain(c.get('title', ''))}")
            if c.get("what"):
                txt.append(f"   发生了什么：{plain(c['what'])}")
            if c.get("why"):
                txt.append(f"   为什么重要：{plain(c['why'])}")
            if c.get("url"):
                txt.append(f"   原文：{c['url']}")
        txt.append("")
    if fun_items:
        txt.append("二、今日摸鱼下饭新片（官英正片）")
        for it in fun_items:
            txt.append(f"- [{plain(it.get('source', '视频'))}] {plain(it.get('title', ''))} ({it.get('url', '')})")
        txt.append("")
    if quote or takeaway:
        txt.append(f"三、1 分钟法经彩蛋 · {plain(bonus.get('topic', 'Law & Economics'))}")
        if quote:
            txt.append(f"“{quote}”")
        if takeaway:
            txt.append(takeaway)
        txt.append("")
    if show_ielts:
        txt.append("📅 2027.03-04 窗口提醒：记得备妥英文听力学/人工耳蜗证明，提前申请 IELTS Special Arrangements。")
        txt.append("")
    txt.append("完整网页日报：https://mystrey.github.io/study-hub/daily/")
    txt.append("21项摸鱼与法经清单：https://mystrey.github.io/study-hub/#law-econ-sec")

    # --- Clean mobile-friendly HTML card ---
    top3_html = []
    for idx, c in enumerate(top3[:3], 1):
        t = esc(c.get("title", ""))
        u = html.escape(str(c.get("url", "")).strip(), quote=True)
        cat = esc(c.get("cat", "精选"))
        what = esc(c.get("what", ""))
        why = esc(c.get("why", ""))
        link = f'<a href="{u}" style="color:#0f172a;text-decoration:none;">{t} ↗</a>' if u else t
        top3_html.append(
            f'<div style="background:#ffffff;border:1px solid #e5e9f0;border-radius:10px;padding:12px 14px;margin-bottom:10px;">'
            f'<div style="font-size:11.5px;font-weight:700;color:#0f766e;margin-bottom:4px;">#{idx} · {cat}</div>'
            f'<div style="font-size:14.5px;font-weight:700;line-height:1.4;margin-bottom:6px;">{link}</div>'
            + (f'<div style="font-size:13px;color:#475569;line-height:1.55;margin-bottom:3px;"><strong style="color:#0f172a;">发生了什么：</strong>{what}</div>' if what else "")
            + (f'<div style="font-size:13px;color:#475569;line-height:1.55;"><strong style="color:#0f172a;">为什么重要：</strong>{why}</div>' if why else "")
            + "</div>"
        )

    sentinel_html = []
    for it in sentinel_items:
        u = html.escape(str(it.get("url", "")).strip(), quote=True)
        sentinel_html.append(
            f'<li style="margin-bottom:6px;line-height:1.5;">'
            f'<a href="{u}" style="color:#991b1b;font-weight:600;text-decoration:none;">{esc(it.get("title", ""))} ↗</a></li>'
        )

    fun_html = []
    for it in fun_items:
        u = html.escape(str(it.get("url", "")).strip(), quote=True)
        fun_html.append(
            f'<li style="margin-bottom:6px;line-height:1.5;">'
            f'<span style="color:#6d28d9;font-weight:600;">[{esc(it.get("source", "视频"))}]</span> '
            f'<a href="{u}" style="color:#1d4ed8;text-decoration:none;">{esc(it.get("title", ""))} ↗</a></li>'
        )

    bonus_html = ""
    if quote or takeaway:
        bonus_html = (
            f'<div style="background:#ecfdf5;border-left:4px solid #0f766e;border-radius:8px;padding:12px 14px;margin:14px 0;">'
            f'<div style="font-size:13.5px;font-weight:700;color:#0f766e;margin-bottom:6px;">三、1 分钟法经彩蛋 · {esc(bonus.get("topic", "Law & Economics"))}</div>'
            + (f'<div style="font-size:13.5px;font-style:italic;color:#0f172a;margin-bottom:6px;">“{esc(quote)}”</div>' if quote else "")
            + (f'<div style="font-size:13px;color:#334155;line-height:1.55;">{esc(takeaway)}</div>' if takeaway else "")
            + "</div>"
        )

    ielts_html = ""
    if show_ielts:
        ielts_html = (
            '<div style="background:#fef3c7;border-left:4px solid #b45309;border-radius:8px;padding:10px 12px;margin:12px 0;font-size:12.8px;color:#78350f;">'
            "📅 <strong>2027.03–04 窗口提醒</strong>：记得备妥英文听力学/人工耳蜗证明，提前联系考点申请 IELTS Special Arrangements。"
            "</div>"
        )

    html_body = f"""<!DOCTYPE html>
<html lang="zh-CN">
<body style="margin:0;padding:14px;background:#f4f6f9;font-family:-apple-system,BlinkMacSystemFont,'PingFang SC','Microsoft YaHei',sans-serif;color:#0f172a;">
  <div style="max-width:640px;margin:0 auto;background:#f8fafc;border:1px solid #e2e8f0;border-radius:14px;overflow:hidden;">
    <div style="background:linear-gradient(90deg,#0f766e,#2563eb);padding:16px 18px;color:#ffffff;">
      <div style="font-size:12px;opacity:0.9;">{esc(date_str)} · 云端免代理直采 {data.get('okSources', 0)}/{data.get('totalSources', 26)} 源</div>
      <div style="font-size:18px;font-weight:800;margin-top:4px;">阿中每日 5 分钟前沿专报（{len(items)} 条）</div>
    </div>
    <div style="padding:16px 18px;">
      {f'<p style="margin:0 0 14px;font-size:13px;color:#475569;line-height:1.6;">{esc(tldr)}</p>' if tldr else ''}
      {f'<div style="background:#fef2f2;border-left:4px solid #dc2626;border-radius:8px;padding:11px 14px;margin:0 0 14px;"><div style="font-size:13.5px;font-weight:800;color:#b91c1c;margin-bottom:6px;">🔥 高信噪比观察哨（监管落地 / JD词频 / XBI周期 / AI替代边界）</div><ul style="margin:0;padding-left:18px;font-size:12.8px;">{"".join(sentinel_html)}</ul></div>' if sentinel_html else ''}
      <div style="font-size:14px;font-weight:800;margin:0 0 8px;color:#0f172a;">一、今日 Top 3 头条</div>
      {''.join(top3_html)}
      {f'<div style="font-size:14px;font-weight:800;margin:14px 0 6px;color:#0f172a;">二、今日摸鱼下饭新片（官英正片）</div><ul style="margin:0;padding-left:18px;font-size:13.2px;">{"".join(fun_html)}</ul>' if fun_html else ''}
      {bonus_html}
      {ielts_html}
      <div style="margin-top:16px;padding-top:14px;border-top:1px solid #e2e8f0;text-align:center;">
        <a href="https://mystrey.github.io/study-hub/daily/" style="display:inline-block;background:#0f172a;color:#ffffff;text-decoration:none;padding:9px 15px;border-radius:8px;font-size:13px;font-weight:700;margin:4px;">打开完整网页日报 ↗</a>
        <a href="https://mystrey.github.io/study-hub/#law-econ-sec" style="display:inline-block;background:#0f766e;color:#ffffff;text-decoration:none;padding:9px 15px;border-radius:8px;font-size:13px;font-weight:700;margin:4px;">21 项摸鱼与法经清单 ↗</a>
      </div>
    </div>
  </div>
</body>
</html>"""

    return subject, "\n".join(txt), html_body


def main():
    dry_run = "--dry-run" in sys.argv
    if not os.path.exists(LATEST_PATH):
        print(f"[SKIP] {LATEST_PATH} not found.")
        return 0

    with open(LATEST_PATH, encoding="utf-8") as f:
        data = json.load(f)

    subject, text_body, html_body = build_email_parts(data)

    if dry_run:
        print(f"[DRY-RUN] subject={subject} | text_len={len(text_body)} | html_len={len(html_body)}")
        print("--- TEXT PREVIEW ---")
        print(text_body)
        return 0

    qq_email = os.environ.get("QQ_EMAIL", "").strip()
    qq_pass = os.environ.get("QQ_SMTP_PASS", "").strip()
    to_email = os.environ.get("TO_EMAIL", "").strip() or qq_email

    if not qq_email or not qq_pass:
        print("[SKIP] QQ_EMAIL or QQ_SMTP_PASS not configured; skipping email push.")
        return 0

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = f"阿中每日专报 <{qq_email}>"
    msg["To"] = to_email
    msg.set_content(text_body)
    msg.add_alternative(html_body, subtype="html")

    with smtplib.SMTP_SSL("smtp.qq.com", 465, timeout=20) as smtp:
        smtp.login(qq_email, qq_pass)
        smtp.send_message(msg)

    print(f"[OK] Sent daily brief email to {to_email} via smtp.qq.com:465")
    return 0


if __name__ == "__main__":
    sys.exit(main())
