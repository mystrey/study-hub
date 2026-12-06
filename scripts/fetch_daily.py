#!/usr/bin/env python3
"""
AZhong Daily 5-Minute Intelligence Crawler (Cloud-First, Zero External Dependencies)
Runs daily at 07:30 Asia/Shanghai on GitHub Actions (US network -> zero GFW blocking)
and publishes daily/data/latest.json + daily/data/archive.json to GitHub Pages.
"""

import concurrent.futures
import datetime
import email.utils
import html
import json
import os
import re
import urllib.parse
import urllib.request

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT_DIR, "daily", "data")
LATEST_PATH = os.path.join(DATA_DIR, "latest.json")
ARCHIVE_PATH = os.path.join(DATA_DIR, "archive.json")

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
TZ_CN = datetime.timezone(datetime.timedelta(hours=8))

CAT_META = {
    "tox": {"label": "计算毒理 / AI 药物", "short": "毒理与AI药", "color": "#0f766e"},
    "fmcg": {"label": "跨国香精香料与日化", "short": "香精与日化", "color": "#ea580c"},
    "pharma": {"label": "全球制药巨头", "short": "制药巨头", "color": "#2563eb"},
    "nih": {"label": "NIH / FDA / 监管", "short": "NIH与监管", "color": "#7c3aed"},
    "aibio": {"label": "AI 生命科学", "short": "AI 生物", "color": "#0891b2"},
    "econ_law": {"label": "经济与法律规制", "short": "经济与法律", "color": "#b45309"},
}


def gnews(query, hl="en-US", gl="US", ceid="US:en"):
    q = urllib.parse.quote(query)
    return f"https://news.google.com/rss/search?q={q}&hl={hl}&gl={gl}&ceid={ceid}"


SOURCES = [
    # 1. 计算毒理 & AI 药物
    {
        "cat": "tox",
        "kind": "pubmed",
        "source": "PubMed·毒理/QSAR/PBPK",
        "term": '(QSAR[Title] OR PBPK[Title] OR ADMET[Title] OR "computational toxicology"[Title/Abstract] OR "read-across"[Title/Abstract])',
        "limit": 5,
    },
    {
        "cat": "tox",
        "kind": "rss",
        "source": "Nature Drug Discovery",
        "url": "https://www.nature.com/nrd.rss",
        "limit": 4,
    },
    {
        "cat": "tox",
        "kind": "rss",
        "source": "Google News·AI制药/毒理",
        "url": gnews('"computational toxicology" OR "AI drug discovery" OR ADMET OR PBPK when:7d'),
        "limit": 4,
    },
    {
        "cat": "tox",
        "kind": "openalex",
        "source": "OpenAlex·AI药物发现",
        "url": "https://api.openalex.org/works?filter=title_and_abstract.search:(%22drug+discovery%22+AND+%22machine+learning%22),from_publication_date:2026-01-01&sort=publication_date:desc&per-page=4&select=id,title,publication_date,doi,primary_location",
        "limit": 4,
    },
    # 2. 跨国香精香料与日化巨头
    {
        "cat": "fmcg",
        "kind": "rss",
        "source": "Perfumer & Flavorist+",
        "url": "https://www.perfumerflavorist.com/rss",
        "limit": 4,
    },
    {
        "cat": "fmcg",
        "kind": "rss",
        "source": "GCI 全球日化工业",
        "url": "https://www.gcimagazine.com/rss",
        "limit": 4,
    },
    {
        "cat": "fmcg",
        "kind": "rss",
        "source": "Google News·跨国日化香精",
        "url": gnews('("L\'Oreal" OR Unilever OR Givaudan OR "dsm-firmenich" OR IFF) (R&D OR fragrance OR safety OR AI OR innovation) when:7d'),
        "limit": 4,
    },
    {
        "cat": "fmcg",
        "kind": "rss",
        "source": "Google News·日化中文",
        "url": gnews("欧莱雅 OR 联合利华 OR 奇华顿 OR 帝斯曼芬美意 OR 国际香料 when:7d", hl="zh-CN", gl="CN", ceid="CN:zh-Hans"),
        "limit": 3,
    },
    {
        "cat": "fmcg",
        "kind": "rss",
        "source": "ACS C&EN·化学安全",
        "url": "https://cen.acs.org/feeds/rss/latestnews.xml",
        "filter_re": r"cosmetic|fragrance|perfume|loreal|unilever|givaudan|firmenich|iff|pfas|toxic|epa|reach|safety",
        "limit": 3,
    },
    # 3. 全球制药巨头
    {
        "cat": "pharma",
        "kind": "rss",
        "source": "BioPharma Dive",
        "url": "https://www.biopharmadive.com/feeds/news/",
        "limit": 5,
    },
    {
        "cat": "pharma",
        "kind": "rss",
        "source": "STAT News",
        "url": "https://www.statnews.com/feed/",
        "limit": 4,
    },
    {
        "cat": "pharma",
        "kind": "rss",
        "source": "Google News·制药巨头",
        "url": gnews('(Novartis OR "Eli Lilly" OR Roche OR Genentech OR Pfizer OR Gilead OR Vertex) (drug OR AI OR pipeline OR FDA) when:5d'),
        "limit": 5,
    },
    {
        "cat": "pharma",
        "kind": "rss",
        "source": "Google News·药企中文",
        "url": gnews("诺华 OR 礼来 OR 罗氏 OR 辉瑞 OR 吉利德 OR 阿斯利康 新药 OR 研发 when:7d", hl="zh-CN", gl="CN", ceid="CN:zh-Hans"),
        "limit": 3,
    },
    # 4. NIH / NIEHS / FDA / EPA 监管政策
    {
        "cat": "nih",
        "kind": "rss",
        "source": "US FDA 官方公告",
        "url": "https://www.fda.gov/about-fda/contact-fda/stay-informed/rss-feeds/press-releases/rss.xml",
        "limit": 5,
    },
    {
        "cat": "nih",
        "kind": "rss",
        "source": "NIH 官方新闻",
        "url": "https://www.nih.gov/news-events/news-releases/feed",
        "limit": 4,
    },
    {
        "cat": "nih",
        "kind": "rss",
        "source": "Google News·NIH/NIEHS/EPA",
        "url": gnews('(NIH OR NIEHS OR FDA OR EPA OR ECHA) (toxicology OR NAMs OR "animal testing" OR pharmacology OR guidance) when:7d'),
        "limit": 4,
    },
    # 5. AI 在生命科学与生物领域
    {
        "cat": "aibio",
        "kind": "rss",
        "source": "Nature Biotechnology",
        "url": "https://www.nature.com/nbt.rss",
        "limit": 4,
    },
    {
        "cat": "aibio",
        "kind": "rss",
        "source": "bioRxiv·生物信息",
        "url": "https://connect.biorxiv.org/biorxiv_xml.php?subject=bioinformatics",
        "limit": 4,
    },
    {
        "cat": "aibio",
        "kind": "rss",
        "source": "Google News·AI生命科学",
        "url": gnews('("AI biology" OR AlphaFold OR "protein design" OR "foundation model" biology) when:7d'),
        "limit": 4,
    },
    # 6. 宏观经济与法律规制
    {
        "cat": "econ_law",
        "kind": "rss",
        "source": "Marginal Revolution·经济",
        "url": "https://marginalrevolution.com/feed",
        "limit": 4,
    },
    {
        "cat": "econ_law",
        "kind": "rss",
        "source": "SCOTUSblog·法律",
        "url": "https://www.scotusblog.com/feed/",
        "limit": 4,
    },
    {
        "cat": "econ_law",
        "kind": "rss",
        "source": "Freakonomics·经济学",
        "url": "https://freakonomics.com/feed/",
        "limit": 3,
    },
    {
        "cat": "econ_law",
        "kind": "rss",
        "source": "Google News·经济与金融",
        "url": gnews('("Federal Reserve" OR "global economy" OR "trade policy" OR "biotech market") when:5d'),
        "limit": 4,
    },
    {
        "cat": "econ_law",
        "kind": "rss",
        "source": "Google News·法律与规制",
        "url": gnews('("patent law" OR "antitrust" OR "AI regulation" OR "FDA regulation") when:5d'),
        "limit": 4,
    },
]


def clean_text(raw):
    if not raw:
        return ""
    s = re.sub(r"<!\[CDATA\[([\s\S]*?)\]\]>", r"\1", str(raw))
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def safe_https(url):
    if not isinstance(url, str):
        return ""
    u = html.unescape(url.strip())
    if u.startswith("http://"):
        u = "https://" + u[7:]
    if not u.startswith("https://") or len(u) > 2000:
        return ""
    return u


def parse_date(raw):
    if not raw:
        now = datetime.datetime.now(TZ_CN)
        return int(now.timestamp() * 1000), now.strftime("%m-%d")
    s = clean_text(raw)
    try:
        dt = email.utils.parsedate_to_datetime(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone.utc)
        dt_cn = dt.astimezone(TZ_CN)
        return int(dt_cn.timestamp() * 1000), dt_cn.strftime("%m-%d")
    except Exception:
        pass
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        try:
            dt = datetime.datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)), tzinfo=TZ_CN)
            return int(dt.timestamp() * 1000), dt.strftime("%m-%d")
        except Exception:
            pass
    now = datetime.datetime.now(TZ_CN)
    return int(now.timestamp() * 1000), now.strftime("%m-%d")


def fetch_url(url, timeout=12):
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": UA,
            "Accept": "application/json, application/rss+xml, application/xml, text/xml;q=0.9, */*;q=0.8",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def fetch_source(src):
    try:
        kind = src["kind"]
        limit = src.get("limit", 4)
        items = []

        if kind == "pubmed":
            es_url = (
                "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
                f"?db=pubmed&term={urllib.parse.quote(src['term'])}&sort=pub+date&retmax={limit}&retmode=json"
            )
            j1 = json.loads(fetch_url(es_url))
            ids = j1.get("esearchresult", {}).get("idlist", [])
            if not ids:
                return True, []
            sum_url = f"https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi?db=pubmed&id={','.join(ids)}&retmode=json"
            j2 = json.loads(fetch_url(sum_url))
            for pid in ids:
                rec = j2.get("result", {}).get(pid, {})
                title = clean_text(rec.get("title", ""))
                if not title:
                    continue
                ts, dstr = parse_date(rec.get("pubdate", ""))
                journal = clean_text(rec.get("source", ""))
                items.append(
                    {
                        "cat": src["cat"],
                        "source": f"PubMed·{journal}" if journal else src["source"],
                        "title": title[:140],
                        "summary": f"PubMed 最新文献（{journal or 'Biomedical Journal'}，PMID: {pid}）",
                        "url": f"https://pubmed.ncbi.nlm.nih.gov/{pid}/",
                        "date": dstr,
                        "ts": ts,
                    }
                )
            return True, items

        if kind == "openalex":
            j = json.loads(fetch_url(src["url"]))
            for w in j.get("results", [])[:limit]:
                title = clean_text(w.get("title", ""))
                raw_url = w.get("doi") or (w.get("primary_location") or {}).get("landing_page_url") or w.get("id") or ""
                url = safe_https(raw_url)
                if not title or not url:
                    continue
                ts, dstr = parse_date(w.get("publication_date", ""))
                venue = clean_text(((w.get("primary_location") or {}).get("source") or {}).get("display_name", ""))
                items.append(
                    {
                        "cat": src["cat"],
                        "source": src["source"],
                        "title": title[:140],
                        "summary": f"期刊/平台：{venue}" if venue else "OpenAlex 最新前沿研究",
                        "url": url,
                        "date": dstr,
                        "ts": ts,
                    }
                )
            return True, items

        # RSS / Atom
        xml = fetch_url(src["url"])
        blocks = re.findall(r"<(?:item|entry)\b[\s\S]*?</(?:item|entry)>", xml, re.I)
        filter_re = re.compile(src["filter_re"], re.I) if src.get("filter_re") else None
        for b in blocks:
            if len(items) >= limit:
                break
            tm = re.search(r"<title[^>]*>([\s\S]*?)</title>", b, re.I)
            lm = re.search(r"<link[^>]*href=[\"']([^\"']+)[\"'][^>]*?/?>", b, re.I) or re.search(
                r"<link[^>]*>([\s\S]*?)</link>", b, re.I
            )
            dm = re.search(
                r"<(?:pubDate|published|updated|dc:date)[^>]*>([\s\S]*?)</(?:pubDate|published|updated|dc:date)>",
                b,
                re.I,
            )
            sm = re.search(r"<(?:description|summary)[^>]*>([\s\S]*?)</(?:description|summary)>", b, re.I)
            title = clean_text(tm.group(1) if tm else "")
            url = safe_https(clean_text(lm.group(1) if lm else ""))
            summary = clean_text(sm.group(1) if sm else "")
            if not title or not url:
                continue
            if filter_re and not filter_re.search(title + " " + summary[:300]):
                continue
            ts, dstr = parse_date(dm.group(1) if dm else "")
            # Avoid duplicate title inside Google News descriptions
            if summary.lower().startswith(title[:30].lower()):
                summary = ""
            items.append(
                {
                    "cat": src["cat"],
                    "source": src["source"],
                    "title": title[:140],
                    "summary": summary[:180],
                    "url": url,
                    "date": dstr,
                    "ts": ts,
                }
            )
        return True, items
    except Exception:
        return False, []


def generate_editorial_with_deepseek(items, today_str):
    api_key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if not api_key or not items:
        return None
    sample_lines = []
    for i, it in enumerate(items[:24], 1):
        sample_lines.append(f"{i}. [{CAT_META[it['cat']]['short']} | {it['source']}] {it['title']} ({it['url']})")
    prompt = (
        f"今天是 {today_str}。你是阿中的「每日 5 分钟前沿专报」总编（模仿 AIVIZENS 极简高密度风格，直白犀利零套话）。\n"
        "请严格基于以下真实采集的公开资讯，返回合法 JSON（不要 markdown 代码块，只输出纯 JSON）：\n"
        "{\n"
        '  "headline": "20字以内今日总标题",\n'
        '  "tldr": "60-90字今日全局导读",\n'
        '  "top3": [\n'
        '    {"title": "中文标题", "cat": "板块名", "what": "发生了什么(1-2句)", "why": "为什么重要(1句)", "impact": "与计算毒理/AI制药/跨国日化药企/申博或法经视野的关系(1句)", "url": "原链接"}\n'
        "  ],\n"
        '  "ielts_bonus": {\n'
        '    "topic": "从今日经济/法律/监管动态提炼的雅思主题",\n'
        '    "phrases": ["C1表达1 — 中文释义", "C1表达2 — 中文释义", "C1表达3 — 中文释义"],\n'
        '    "sentence": "1句可直接用于 IELTS Task 2 的英文高分论点句"\n'
        "  }\n"
        "}\n\n"
        "今日采集原文列表：\n" + "\n".join(sample_lines)
    )
    body = json.dumps(
        {
            "model": "deepseek-chat",
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.3,
            "response_format": {"type": "json_object"},
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        "https://api.deepseek.com/chat/completions",
        data=body,
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            content = data["choices"][0]["message"]["content"]
            return json.loads(content)
    except Exception as e:
        print("DeepSeek editorial skipped:", e)
        return None


def main():
    os.makedirs(DATA_DIR, exist_ok=True)
    now = datetime.datetime.now(TZ_CN)
    today_str = now.strftime("%Y-%m-%d")
    updated_label = now.strftime("%m-%d %H:%M")

    ok_sources = 0
    raw_items = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as ex:
        futs = [ex.submit(fetch_source, s) for s in SOURCES]
        for f in concurrent.futures.as_completed(futs):
            ok, items = f.result()
            if ok and items:
                ok_sources += 1
            raw_items.extend(items)

    # Deduplicate and balance across all 6 categories (up to 8 per category)
    seen = set()
    raw_items.sort(key=lambda x: x.get("ts", 0), reverse=True)
    per_cat = {}
    balanced = []
    for it in raw_items:
        key = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", it["title"].lower())[:40]
        if not key or key in seen:
            continue
        seen.add(key)
        c = it["cat"]
        per_cat[c] = per_cat.get(c, 0) + 1
        if per_cat[c] <= 8:
            balanced.append(it)

    editorial = generate_editorial_with_deepseek(balanced, today_str)
    if not editorial:
        # Clean automatic editorial fallback when DEEPSEEK_API_KEY is not set
        top_picks = []
        picked_cats = set()
        for it in balanced:
            if it["cat"] not in picked_cats and len(top_picks) < 3:
                picked_cats.add(it["cat"])
                top_picks.append(
                    {
                        "title": it["title"],
                        "cat": CAT_META[it["cat"]]["short"],
                        "what": it["summary"] or f"来源：{it['source']}（{it['date']}）",
                        "why": f"覆盖你的核心关注板块「{CAT_META[it['cat']]['label']}」，点击直达原文或一键交由 DeepSeek 深度精读。",
                        "impact": "点顶部「一键复制给 AI 5分钟精读」可秒出完整中文深度拆解与雅思词伙。",
                        "url": it["url"],
                    }
                )
        editorial = {
            "headline": f"{today_str} 六大前沿板块精选（{len(balanced)} 条）",
            "tldr": f"已由云端直采 {ok_sources}/{len(SOURCES)} 个全球权威信源，覆盖计算毒理、AI制药、跨国香精日化、药企巨头、NIH/FDA 及经济法律。",
            "top3": top_picks,
            "ielts_bonus": {
                "topic": "Regulatory Science & Innovation Policy",
                "phrases": [
                    "regulatory bottleneck — 监管瓶颈",
                    "risk-benefit trade-off — 风险与收益权衡",
                    "empirical validation — 实证验证",
                ],
                "sentence": "Transparent empirical validation is essential if computational alternatives are to earn regulatory trust and replace legacy animal testing.",
            },
            "ai_generated": False,
        }
    else:
        editorial["ai_generated"] = True

    payload = {
        "date": today_str,
        "updatedAt": now.isoformat(),
        "updatedLabel": updated_label,
        "okSources": ok_sources,
        "totalSources": len(SOURCES),
        "categories": CAT_META,
        "editorial": editorial,
        "items": balanced,
    }

    with open(LATEST_PATH, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    # Maintain rolling 14-day archive
    archive = []
    if os.path.exists(ARCHIVE_PATH):
        try:
            archive = json.loads(open(ARCHIVE_PATH, encoding="utf-8").read())
        except Exception:
            archive = []
    archive = [d for d in archive if d.get("date") != today_str]
    archive.insert(0, payload)
    archive = archive[:14]
    with open(ARCHIVE_PATH, "w", encoding="utf-8") as f:
        json.dump(archive, f, ensure_ascii=False, indent=2)

    print(f"[OK] {today_str} | sources={ok_sources}/{len(SOURCES)} | items={len(balanced)} | ai={editorial.get('ai_generated')}")
    for c, cnt in sorted(per_cat.items()):
        print(f"  - {c}: {cnt}")


if __name__ == "__main__":
    main()
