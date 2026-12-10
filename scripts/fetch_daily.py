#!/usr/bin/env python3
"""
AZhong Daily 5-Minute Intelligence Crawler (High-Signal, Zero-Cost Cloud Edition)
Runs daily at 07:30 Asia/Shanghai on GitHub Actions (US network -> zero GFW blocking)
and publishes purified daily/data/latest.json + daily/data/archive.json to GitHub Pages.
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
    "sentinel": {"label": "高信噪比观察哨（监管/JD/XBI/AI边界）", "short": "观察哨", "color": "#dc2626"},
    "tox": {"label": "计算毒理 / PBPK / NAMs", "short": "毒理与PBPK", "color": "#0f766e"},
    "fmcg": {"label": "香精香料与日化研发", "short": "香精与日化", "color": "#ea580c"},
    "pharma": {"label": "跨国药企研发管线", "short": "制药巨头", "color": "#2563eb"},
    "nih": {"label": "NIH / FDA / EPA / ECHA", "short": "监管科学", "color": "#7c3aed"},
    "aibio": {"label": "小分子与蛋白 AI 制药", "short": "AI 制药", "color": "#0891b2"},
    "econ_law": {"label": "法经济学与规制政策", "short": "经济与法律", "color": "#b45309"},
    "fun": {"label": "摸鱼下饭 · 精准英字视频", "short": "摸鱼下饭", "color": "#9333ea"},
}

# Hard global noise, paywall, stock-ticker, PR fluff, and pure-omics pipeline blocklist
NOISE_RE = re.compile(
    r"(?:^STAT\+:|paywall|subscribe to read|stock price|quote & history|yahoo!? finance|"
    r"earnings call|quarterly dividend|share price|author correction|publisher correction|"
    r"corrigendum|erratum|retraction notice|phytochemical|agrobacterium|plant extract|"
    r"essential oil|hair dry|shampoo|lip gloss|mascara|color of the year|pantone|beatles|"
    r"lead azide|assorted links|\brip\b|riemann|ehlers-danlos|tobacco 21|school vaccine|"
    r"spatial omics|single-cell|scrna|rna-seq|transcript assignment|deconvolution|monocot|"
    r"公益培训|美丽事业|美妆公益|进博会.*论坛|联名款|彩妆新品|明星代言)",
    re.I,
)


def gnews(query, hl="en-US", gl="US", ceid="US:en"):
    q = urllib.parse.quote(query)
    return f"https://news.google.com/rss/search?q={q}&hl={hl}&gl={gl}&ceid={ceid}"


SOURCES = [
    # 0. 高信噪比观察哨（监管落地 / 真实 JD 词频 / 医药资本周期 XBI / AI 替代边界）
    {
        "cat": "sentinel",
        "kind": "xbi",
        "source": "医药资本周期哨·XBI指数",
        "url": "https://query1.finance.yahoo.com/v8/finance/chart/XBI?range=1mo&interval=1d",
        "limit": 1,
    },
    {
        "cat": "sentinel",
        "kind": "rss",
        "source": "监管落地哨·FDA/EMA/PARC",
        "url": gnews('(FDA (NAMs OR MIDD OR ISTAND OR "new approach methodologies" OR "model-informed drug development")) OR ("EU PARC" OR (EMA (NGRA OR NAMs))) when:30d'),
        "limit": 3,
    },
    {
        "cat": "sentinel",
        "kind": "github_org",
        "source": "AI替代边界哨·Spjuth/pharmbio",
        "url": "https://api.github.com/orgs/pharmbio/repos?sort=pushed&per_page=5",
        "limit": 2,
    },
    {
        "cat": "sentinel",
        "kind": "openalex",
        "source": "AI替代边界哨·保形预测/毒理基准",
        "url": "https://api.openalex.org/works?filter=title_and_abstract.search:%22conformal+prediction%22,title_and_abstract.search:toxicology,from_publication_date:2025-01-01&sort=publication_date:desc&per-page=3&select=id,title,publication_date,doi,primary_location",
        "limit": 2,
    },
    {
        "cat": "sentinel",
        "kind": "rss",
        "source": "医药资本周期哨·XBI/美联储利率",
        "url": gnews('(XBI OR "biotech funding" OR "biotech IPO" OR "biotech VC") ("Federal Reserve" OR "interest rate" OR "rate cut" OR "Nasdaq" OR "US biotech") -stock -quote when:21d'),
        "limit": 2,
    },
    {
        "cat": "sentinel",
        "kind": "jd_anchor",
        "source": "真实JD词频哨·大厂直查",
        "limit": 1,
    },
    # 1. 计算毒理 / QSAR / PBPK / NAMs
    {
        "cat": "tox",
        "kind": "pubmed",
        "source": "PubMed·毒理/PBPK/NAMs",
        "term": '("computational toxicology"[Title/Abstract] OR "applicability domain"[Title/Abstract] OR PBPK[Title] OR QIVIVE[Title/Abstract] OR "new approach methodologies"[Title/Abstract] OR "read-across"[Title/Abstract] OR ToxCast[Title/Abstract] OR Tox21[Title/Abstract]) NOT (phytochemical OR "plant extract" OR Agrobacterium)',
        "limit": 4,
    },
    {
        "cat": "tox",
        "kind": "rss",
        "source": "Nature Drug Discovery",
        "url": "https://www.nature.com/nrd.rss",
        "limit": 3,
    },
    {
        "cat": "tox",
        "kind": "rss",
        "source": "GNews·计算毒理/PBPK",
        "url": gnews('("computational toxicology" OR PBPK OR pharmacometrics OR QSAR OR ADMET OR "new approach methodologies") when:14d'),
        "limit": 4,
    },
    # 2. 跨国香精香料与日化巨头（严格限 R&D / 安全 / NAMs / 合规 / 反垄断 / 并购）
    {
        "cat": "fmcg",
        "kind": "rss",
        "source": "GNews·香精日化研发安全",
        "url": gnews('("L\'Oreal" OR Unilever OR Givaudan OR "dsm-firmenich" OR IFF OR RIFM) (toxicology OR safety OR "animal-free" OR NAMs OR "R&D" OR antitrust OR AI OR acquisition OR research) when:14d'),
        "limit": 5,
    },
    {
        "cat": "fmcg",
        "kind": "rss",
        "source": "GNews·日化研发中文",
        "url": gnews('(欧莱雅 OR 联合利华 OR 奇华顿 OR 帝斯曼芬美意 OR 国际香料) (研发 OR 毒理 OR 安全评估 OR 替代实验 OR AI OR 收购 OR 反垄断) when:14d', hl="zh-CN", gl="CN", ceid="CN:zh-Hans"),
        "limit": 3,
    },
    {
        "cat": "fmcg",
        "kind": "rss",
        "source": "Perfumer & Flavorist+",
        "url": "https://www.perfumerflavorist.com/rss",
        "filter_re": r"research|r&d|safety|toxic|regulat|rifm|ifra|ai\b|iff\b|givaudan|firmenich|acqui|antitrust|sustainab|biotech|ferment",
        "limit": 3,
    },
    {
        "cat": "fmcg",
        "kind": "rss",
        "source": "ACS C&EN·化学品安全",
        "url": "https://cen.acs.org/feeds/rss/latestnews.xml",
        "filter_re": r"cosmetic|fragrance|loreal|unilever|givaudan|firmenich|iff\b|pfas|toxicolog|epa\b|echa|reach\b|endocrine",
        "limit": 3,
    },
    # 3. 跨国制药巨头（研发、管线、AI、DMPK、FDA 审批、并购）
    {
        "cat": "pharma",
        "kind": "rss",
        "source": "BioPharma Dive",
        "url": "https://www.biopharmadive.com/feeds/news/",
        "limit": 4,
    },
    {
        "cat": "pharma",
        "kind": "rss",
        "source": "STAT News",
        "url": "https://www.statnews.com/feed/",
        "filter_re": r"fda|drug|pharma|biotech|trial|novartis|lilly|roche|pfizer|gilead|merck|vertex|nih|ai\b|cancer|therapy",
        "limit": 3,
    },
    {
        "cat": "pharma",
        "kind": "rss",
        "source": "GNews·制药巨头研发",
        "url": gnews('(Novartis OR "Eli Lilly" OR Roche OR Genentech OR Pfizer OR Gilead OR Vertex OR AstraZeneca) (FDA OR pipeline OR "AI drug" OR "R&D" OR acquisition OR clinical) -stock -quote when:7d'),
        "limit": 4,
    },
    {
        "cat": "pharma",
        "kind": "rss",
        "source": "GNews·药企研发中文",
        "url": gnews('(诺华 OR 礼来 OR 罗氏 OR 辉瑞 OR 吉利德 OR 阿斯利康) (研发 OR 临床 OR 获批 OR AI制药 OR 收购) when:7d', hl="zh-CN", gl="CN", ceid="CN:zh-Hans"),
        "limit": 3,
    },
    # 4. NIH / NIEHS / FDA / EPA / ECHA 监管科学
    {
        "cat": "nih",
        "kind": "rss",
        "source": "US FDA 官方公告",
        "url": "https://www.fda.gov/about-fda/contact-fda/stay-informed/rss-feeds/press-releases/rss.xml",
        "limit": 4,
    },
    {
        "cat": "nih",
        "kind": "rss",
        "source": "NIH 官方新闻",
        "url": "https://www.nih.gov/news-events/news-releases/feed",
        "limit": 3,
    },
    {
        "cat": "nih",
        "kind": "rss",
        "source": "GNews·NIH/FDA/EPA/ECHA",
        "url": gnews('(NIH OR NIEHS OR "FDA CDER" OR EPA OR ECHA OR EMA) (toxicology OR NAMs OR "animal testing" OR PBPK OR guidance OR PFAS OR REACH OR "drug approval") when:7d'),
        "limit": 4,
    },
    # 5. 小分子与蛋白-配体 AI 制药（严格避开纯 scRNA-seq 流水线）
    {
        "cat": "aibio",
        "kind": "openalex",
        "source": "OpenAlex·AI制药",
        "url": "https://api.openalex.org/works?filter=title_and_abstract.search:(%22drug+discovery%22+AND+%22machine+learning%22),from_publication_date:2026-01-01&sort=publication_date:desc&per-page=4&select=id,title,publication_date,doi,primary_location",
        "limit": 3,
    },
    {
        "cat": "aibio",
        "kind": "rss",
        "source": "Nature Biotechnology",
        "url": "https://www.nature.com/nbt.rss",
        "limit": 3,
    },
    {
        "cat": "aibio",
        "kind": "rss",
        "source": "GNews·AI药物与蛋白设计",
        "url": gnews('("AI drug discovery" OR "de novo protein design" OR AlphaFold OR cheminformatics OR OpenADMET OR "molecular machine learning") when:10d'),
        "limit": 4,
    },
    # 6. 法经济学与规制政策（聚焦专利/反垄断/医药监管/AI法/经济政策，零八卦）
    {
        "cat": "econ_law",
        "kind": "rss",
        "source": "SCOTUSblog·法律判例",
        "url": "https://www.scotusblog.com/feed/",
        "limit": 3,
    },
    {
        "cat": "econ_law",
        "kind": "rss",
        "source": "Freakonomics·经济学",
        "url": "https://freakonomics.com/feed/",
        "limit": 2,
    },
    {
        "cat": "econ_law",
        "kind": "rss",
        "source": "NPR Planet Money·带文稿",
        "url": "https://feeds.npr.org/510289/podcast.xml",
        "limit": 3,
    },
    {
        "cat": "econ_law",
        "kind": "rss",
        "source": "Lawfare·科技与法律",
        "url": "https://www.lawfaremedia.org/feeds/articles",
        "limit": 3,
    },
    {
        "cat": "econ_law",
        "kind": "rss",
        "source": "GNews·专利/反垄断/AI法",
        "url": gnews('("patent law" OR antitrust OR "pharmaceutical patent" OR "AI regulation" OR "health insurance" law OR "FDA" lawsuit) when:7d'),
        "limit": 3,
    },
    {
        "cat": "econ_law",
        "kind": "rss",
        "source": "GNews·经济与医药政策",
        "url": gnews('("health economics" OR "drug pricing" OR "biotech funding" OR "labor market" economics OR "regulatory policy") -Trump when:7d'),
        "limit": 3,
    },
    # 7. 摸鱼下饭（官方精准英字 YouTube 频道正片，自动过滤 Shorts）
    {
        "cat": "fun",
        "kind": "rss",
        "source": "Wendover Productions·商业规则",
        "url": "https://www.youtube.com/feeds/videos.xml?channel_id=UC9RM-iSvTu1uPJb8X5yp3EQ",
        "skip_shorts": True,
        "limit": 3,
    },
    {
        "cat": "fun",
        "kind": "rss",
        "source": "Vox·现象拆解",
        "url": "https://www.youtube.com/feeds/videos.xml?channel_id=UCLXo7UDZvByw2ixzpQCufnA",
        "skip_shorts": True,
        "limit": 3,
    },
    {
        "cat": "fun",
        "kind": "rss",
        "source": "LegalEagle·律师吐槽",
        "url": "https://www.youtube.com/feeds/videos.xml?channel_id=UCpa-Zb0ZcQjTCPP1Dx_1M8Q",
        "skip_shorts": True,
        "limit": 3,
    },
]


def clean_text(raw):
    if not raw:
        return ""
    s = re.sub(r"<!\[CDATA\[([\s\S]*?)\]\]>", r"\1", str(raw))
    s = html.unescape(s)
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


def is_noise(title, summary=""):
    return bool(NOISE_RE.search(f"{title} {summary[:160]}"))


def title_tokens(title):
    words = re.findall(r"[a-z0-9]{3,}|[\u4e00-\u9fff]{2,}", title.lower())
    stop = {"the", "and", "for", "with", "from", "that", "this", "are", "was", "new", "first", "using"}
    return set(w for w in words if w not in stop)


def is_near_duplicate(title, existing_token_sets):
    toks = title_tokens(title)
    if len(toks) < 3:
        return False
    for prev in existing_token_sets:
        inter = len(toks & prev)
        union = len(toks | prev)
        if union > 0 and (inter / union) >= 0.45:
            return True
    return False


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

        if kind == "xbi":
            j = None
            for u in (
                src["url"],
                src["url"].replace("query1.finance.yahoo.com", "query2.finance.yahoo.com"),
            ):
                try:
                    req = urllib.request.Request(
                        u,
                        headers={"User-Agent": UA, "Accept": "application/json"},
                    )
                    with urllib.request.urlopen(req, timeout=12) as resp:
                        j = json.loads(resp.read().decode("utf-8", errors="replace"))
                    break
                except Exception:
                    continue
            if not j:
                return False, []
            res = (j.get("chart") or {}).get("result") or []
            if not res:
                return False, []
            meta = res[0].get("meta") or {}
            closes = [x for x in (((res[0].get("indicators") or {}).get("quote") or [{}])[0].get("close") or []) if x is not None]
            price = meta.get("regularMarketPrice") or (closes[-1] if closes else None)
            prev = closes[-2] if len(closes) >= 2 else meta.get("chartPreviousClose")
            m0 = closes[0] if closes else None
            if price is None:
                return False, []
            day_pct = ((price - prev) / prev * 100.0) if prev else 0.0
            mo_pct = ((price - m0) / m0 * 100.0) if m0 else 0.0
            now_cn = datetime.datetime.now(TZ_CN)
            sign_d = "+" if day_pct >= 0 else ""
            sign_m = "+" if mo_pct >= 0 else ""
            items.append(
                {
                    "cat": src["cat"],
                    "source": src["source"],
                    "title": f"[资本周期哨] 美国生物科技指数 XBI 现报 ${price:.2f}（日 {sign_d}{day_pct:.2f}% ｜ 近1月 {sign_m}{mo_pct:.2f}%）",
                    "summary": "医药研发高度吃融资利率：跟踪 XBI 与美联储利率节奏，判断大厂与 Biotech 扩张招聘窗口。",
                    "url": "https://finance.yahoo.com/quote/XBI/",
                    "date": now_cn.strftime("%m-%d"),
                    "ts": int(now_cn.timestamp() * 1000) + 5000,
                }
            )
            return True, items

        if kind == "github_org":
            repos = json.loads(fetch_url(src["url"]))
            if not isinstance(repos, list):
                return False, []
            priority = ("chemsafe", "repuragent", "phenaros", "agent", "conformal", "tox", "cpsign")
            repos.sort(
                key=lambda r: (
                    0 if any(k in (r.get("name") or "").lower() for k in priority) else 1,
                    -(parse_date(r.get("pushed_at", ""))[0]),
                )
            )
            for r in repos:
                if len(items) >= limit:
                    break
                rname = clean_text(r.get("name", ""))
                desc = clean_text(r.get("description", ""))
                rurl = safe_https(r.get("html_url", ""))
                if not rname or not rurl:
                    continue
                ts, dstr = parse_date(r.get("pushed_at", ""))
                items.append(
                    {
                        "cat": src["cat"],
                        "source": src["source"],
                        "title": f"[AI边界哨] Ola Spjuth/pharmbio 更新 {rname}：{desc or '自动化实验与 Agentic 毒理仓库'}",
                        "summary": "盯紧自动化实验 + Agentic 毒理工作流（chemsafe-agent / Phenaros），锚定基准设计、脏数据审计与保形预测拒判价值。",
                        "url": rurl,
                        "date": dstr,
                        "ts": ts,
                    }
                )
            return True, items

        if kind == "jd_anchor":
            now_cn = datetime.datetime.now(TZ_CN)
            half_year_note = (
                "【本月为半年 JD 词频复盘窗口】" if now_cn.month in (1, 7) else "每半年（1月/7月）定时扫一次"
            )
            items.append(
                {
                    "cat": src["cat"],
                    "source": src["source"],
                    "title": f"[真实JD词频哨] BioSpace 直查 Roche/Novartis/AZ/Lilly/Certara 毒理与 PBPK 在招岗位",
                    "summary": f"{half_year_note}：直接看 Computational Toxicologist / Pharmacometrics / PBPK 真实岗位词频，看大厂真正付钱的工具链与监管能力。",
                    "url": "https://www.biospace.com/jobs/?Keywords=Computational+Toxicology+OR+Pharmacometrics+OR+PBPK",
                    "date": now_cn.strftime("%m-%d"),
                    "ts": int(now_cn.timestamp() * 1000) - 1000,
                }
            )
            return True, items

        if kind == "pubmed":
            es_url = (
                "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
                f"?db=pubmed&term={urllib.parse.quote(src['term'])}&sort=pub+date&retmax={limit + 4}&retmode=json"
            )
            j1 = json.loads(fetch_url(es_url))
            ids = j1.get("esearchresult", {}).get("idlist", [])
            if not ids:
                return True, []
            sum_url = f"https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi?db=pubmed&id={','.join(ids)}&retmode=json"
            j2 = json.loads(fetch_url(sum_url))
            for pid in ids:
                if len(items) >= limit:
                    break
                rec = j2.get("result", {}).get(pid, {})
                title = clean_text(rec.get("title", ""))
                if not title or is_noise(title):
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
            for w in j.get("results", []):
                if len(items) >= limit:
                    break
                title = clean_text(w.get("title", ""))
                raw_url = w.get("doi") or (w.get("primary_location") or {}).get("landing_page_url") or w.get("id") or ""
                url = safe_https(raw_url)
                if not title or not url or is_noise(title):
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
            if not title or not url or is_noise(title, summary):
                continue
            if src.get("skip_shorts") and "/shorts/" in url.lower():
                continue
            if filter_re and not filter_re.search(title + " " + summary[:300]):
                continue
            ts, dstr = parse_date(dm.group(1) if dm else "")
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
        '    {"title": "中文标题", "cat": "板块名", "what": "发生了什么(1-2句)", "why": "为什么重要(1句)", "impact": "关联4大观察哨(监管落地FDA NAMs/MIDD与EMA PARC、大厂JD工具链、XBI/利率资本周期、Spjuth/Agentic毒理与保形预测边界)或主线科研(1句)", "url": "原链接"}\n'
        "  ],\n"
        '  "ielts_bonus": {\n'
        '    "topic": "今日 1 分钟法经吃瓜彩蛋标题",\n'
        '    "quote": "从今日经济/法律/摸鱼下饭新片里摘 1 句最带感的英文原话或标题（自然大白话即可，不堆生僻词）",\n'
        '    "takeaway": "2 句大白话拆解背后谁赚了、谁亏了，或触发了什么好玩的规则/激励漏洞（严禁背单词和考试说教）"\n'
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

    # Deduplicate (exact + near-duplicate Jaccard) & keep tight 5 per category (max 30 high-signal items)
    seen_exact = set()
    seen_tokens = []
    raw_items.sort(key=lambda x: x.get("ts", 0), reverse=True)
    per_cat = {}
    balanced = []
    for it in raw_items:
        key = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", it["title"].lower())[:40]
        if not key or key in seen_exact:
            continue
        if is_near_duplicate(it["title"], seen_tokens):
            continue
        c = it["cat"]
        cap = 6 if c == "sentinel" else 5
        if per_cat.get(c, 0) >= cap:
            continue
        seen_exact.add(key)
        seen_tokens.append(title_tokens(it["title"]))
        per_cat[c] = per_cat.get(c, 0) + 1
        balanced.append(it)

    editorial = generate_editorial_with_deepseek(balanced, today_str)
    if not editorial:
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
                        "why": f"精准命中你的核心赛道「{CAT_META[it['cat']]['label']}」，零付费墙可直达原文。",
                        "impact": "在 DSH Go 里点「5分钟日报」或点右上角复制，单次不到 ¥0.01 即可生成深度中文精读。",
                        "url": it["url"],
                    }
                )
        editorial = {
            "headline": f"{today_str} 高信噪比精选（{len(balanced)} 条）",
            "tldr": f"已去噪提纯并直采 {ok_sources}/{len(SOURCES)} 个免费全球权威源，剔除付费墙/股价页/营销软文与纯组学流水线，严格对齐你的五高赛道。",
            "top3": top_picks,
            "ielts_bonus": {
                "topic": "今日 1 分钟法经 / 摸鱼彩蛋",
                "quote": (
                    next((it["title"] for it in balanced if it["cat"] in ("econ_law", "fun")), "")
                    or "Good rules align incentives instead of fighting human nature."
                ),
                "takeaway": "打开「摸鱼下饭」或「经济与法律」Tab 挑 1 条带官英字幕/文字稿的新片或播客，图一乐顺手养语感，绝不背词打卡。",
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
