"""On-demand, local selection of AIHOT stories for the one authorized group."""

from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from html import unescape
import re
import time
from urllib.parse import urlsplit
from xml.etree import ElementTree

from .account_quota import BJT
from .aihot_client import beijing
from .core import digest, normalize, unsafe
from .public_web import public_url


# Only these public terms can become API/search queries. Free text stays local.
PRODUCTS = {
    "Codex": "openai.com",
    "ChatGPT": "openai.com",
    "OpenAI": "openai.com",
    "GPT": "openai.com",
    "Claude Code": "claude.com",
    "Claude": "anthropic.com",
    "Anthropic": "anthropic.com",
    "Gemini": "google.dev",
    "DeepMind": "deepmind.google",
    "Google": "blog.google",
    "GitHub Copilot": "github.blog",
    "Copilot": "github.blog",
    "GitHub": "github.blog",
    "Cursor": "cursor.com",
    "DeepSeek": "deepseek.com",
    "Qwen": "qwen.ai",
    "通义千问": "qwen.ai",
    "Kimi": "kimi.com",
    "Grok": "x.ai",
    "豆包": "volcengine.com",
    "智谱": "z.ai",
    "GLM": "z.ai",
    "MiniMax": "minimax.io",
    "MCP": "modelcontextprotocol.io",
    "Hugging Face": "huggingface.co",
}
DEV = re.compile(
    r"Codex|Claude|编程|开发者|代码|开源|API|模型|调价|降价|价格|推理|SDK|GitHub|Agent|智能体", re.I
)
RESERVED = re.compile(
    r"报错|异常|错误|排查|失败|调试|断流|超时|不工作|无法|怎么用|怎么装|如何安装|配置|写代码|"
    r"服务器|防火墙|诊断|监控|CPR|Sub2API|账号|帐号|密钥|用量|费用排行|余额|重置|"
    r"(?<![A-Za-z])key(?![A-Za-z])|tokens?\s*(?:排行|排名|消耗|统计|费用)|401|403|429|5\d\d\b",
    re.I,
)
NEWS = re.compile(
    r"动态|大事|热点|热门|最热|快讯|要闻|消息|新闻|资讯|日报|简报|速览|头条|动向|新鲜事|值得(?:关注|看)|"
    r"更新了|发布了|新发布|进展|最近.{0,12}更新|最新.{0,8}(?:变化|发布|更新)|新动静|新功能|新东西|新模型"
)
RECENT = re.compile(
    r"今天|今日|昨天|昨日|刚刚|现在|最新|最近|近[一七7]|过去|这周|本周|上周|这两天|这几天|本月"
)
NUMBER = re.compile(
    r"(?:第\s*|(?:展开|原文|分析|细说|详解|说说)\s*)([1-9]\d?|[一二三四五六七八九十])\s*(?:条|个|则|项)"
)
FOLLOW = re.compile(
    r"原文|链接|来源|展开|细说|详解|说说|详细|具体说|来龙去脉|影响|帮助|值得.{0,6}(?:升|用|迁移)|建议升级|需要升级|怎么看|怎么接入|有什么用|有啥用"
)
DEEP = re.compile(
    r"影响|帮助|分析|建议|值得|升级|项目|成本|接入|怎么看|风险|迁移|有啥用|有什么用|对比|区别|利弊|意味着|怎么选"
)
FRESH = timedelta(hours=24)
MISS = "没能定位到这份简报，请引用 15 分钟内的原消息，或带上新闻标题再问。"
PICK = "群里有多份简报，请引用你想问的那一份，并写明第几条。"


def product(text):
    return next(
        (name for name in PRODUCTS if re.search(r"(?<![a-z])" + re.escape(name) + r"(?![a-z])", text, re.I)),
        "",
    )


@dataclass(frozen=True)
class Query:
    kind: str
    keyword: str = ""
    category: str = ""
    limit: int = 3
    only: bool = False
    index: int = 0
    topic: str = ""
    focus: str = ""


def _follow_query(text, index=0):
    if not DEEP.search(text):
        return Query("detail", index=index)
    # Select a public question, never forward a user's project description.
    focus = next(
        (
            question
            for pattern, question in (
                ("成本|价格|费用", "成本变化和评估方法"),
                ("风险|安全", "兼容性和风险"),
                ("升级|迁移", "升级或迁移的条件"),
                ("接入|集成", "接入方法和前置条件"),
                ("对比|区别|怎么选", "选型依据和取舍"),
            )
            if re.search(pattern, text)
        ),
        "对开发项目的实际影响",
    )
    return Query("analysis", index=index, focus=focus)


def request_for(text, has_brief=False, quoted=False):
    if RESERVED.search(text):
        return None
    mentioned = bool(re.search(r"aihot", text, re.I))
    topic = product(text)
    ai = bool(re.search(r"(?<![a-z])ai(?![a-z])|人工智能|大模型|智能体|AI圈", text, re.I))
    news = bool(
        NEWS.search(text)
        or RECENT.search(text)
        and re.search(r"有啥|有什么|有哪些|发生|更新|发布|变化|开源|论文|讨论|价格|降价|AI圈|AI 圈", text)
    )
    num = NUMBER.search(text)
    numbered_news = bool(re.search(r"原文|简报|资讯|新闻|展开|条(?:对我们|值得升级|有什么影响)", text))
    if (
        num
        and (quoted or has_brief or numbered_news)
        and (FOLLOW.search(text) or DEEP.search(text) or re.fullmatch(r"第\s*.\s*条呢?[?？。 ]*", text))
    ):
        token = num[1]
        index = int(token) if token.isdigit() else "一二三四五六七八九十".index(token) + 1
        return _follow_query(text, index)
    if not news and (has_brief or quoted) and (FOLLOW.search(text) or DEEP.search(text)):
        if quoted or re.fullmatch(
            r"(?:那|这|这个|这些|它|上面|刚才|上条|这条|这件事|这次|请|给我|发我|能否|帮我|那这)?"
            r"(?:对(?:我们|我|开发|项目|团队|业务|现有){0,4})?"
            r"(?:有啥|有什么|会有|有何|有|的|要|是否|还|需要|值得|怎么|能|会|该不该|可以|哪些){0,4}"
            r"(?:帮助|影响|用|升级|迁移|接入|展开|具体说|细说|原文|来源|链接|风险|分析|建议|看)"
            r"(?:链接|看看|一点|一下|吗|么|呢|说说|多大|[?？。! ])*",
            text,
        ):
            return _follow_query(text)
    if not (mentioned or (topic or ai) and news):
        return None
    if not mentioned and re.search(
        r"怎么修|怎么办|为什么|帮我写|如何解决|升级后|更新后|版本号|(?:怎么|如何)(?:安装|升级|更新)", text
    ):
        return None
    kind = (
        "daily"
        if "日报" in text
        else "hot"
        if re.search(r"最热|热榜|热点榜|大家.{0,5}讨论", text)
        else "items"
    )
    category = next(
        (
            key
            for word, key in (
                ("论文|研究进展", "paper"),
                ("行业|产业", "industry"),
                ("教程", "tip"),
                ("观点", "opinion"),
                ("模型发布", "ai-models"),
            )
            if re.search(word, text)
        ),
        "",
    )
    label = next(
        (
            w
            for w in ("开源", "价格", "降价", "编程", "智能体", "Agent", "API")
            if w.casefold() in text.casefold()
        ),
        "",
    )
    n = re.search(r"([1-9]\d?|[一二三四五六七八九十])\s*条", text)
    count = (int(n[1]) if n[1].isdigit() else "一二三四五六七八九十".index(n[1]) + 1) if n else 3
    return Query(kind, topic, category, min(6, count), mentioned, topic=label)


@dataclass(frozen=True)
class Story:
    title: str
    summary: str
    source: str
    at: datetime
    url: str
    original: str
    stamp: str = ""


@dataclass(frozen=True)
class Reply:
    text: str
    stories: tuple = ()
    urls: tuple = ()
    usage: dict | None = None


def quoted_digest(raw, self_id):
    """Never copy an incoming quote to a model or use its links as evidence."""
    quote = raw.get("quote")
    if raw.get("type") != 49 or raw.get("appMessageType") != 57 or not isinstance(quote, dict):
        return ""
    value = quote.get("embeddedText")
    if (
        quote.get("state") != "embedded"
        or quote.get("senderId") not in (None, "", self_id)
        or not isinstance(value, str)
        or not 0 < len(value) <= 2000
    ):
        return "unresolved"
    return digest(normalize(value).strip())


class Briefs:
    def __init__(self):
        self.sent = deque(maxlen=100)

    def purge(self, now):
        while self.sent and now - self.sent[0][0] >= 900:
            self.sent.popleft()

    def remember(self, now, group, subject, text, stories):
        self.purge(now)
        self.sent.append((now, group, subject, digest(normalize(text).strip()), stories))

    def lookup(self, now, group, subject, quote, index, *, previous_brief=False):
        self.purge(now)
        recent = [v for v in reversed(self.sent) if v[1] == group]
        if quote:
            matches = [v for v in recent if v[3] == quote]
            if not matches or any(m[4] != matches[0][4] for m in matches):
                return MISS
            current = matches[0]
        else:
            own = next((v for v in recent if v[2] == subject), None)
            if previous_brief and not own:
                return MISS
            if not own and len(recent) > 1:
                return PICK
            current = own or (recent[0] if recent else None)
        if current is None:
            return MISS
        stories = current[4]
        if not index and len(stories) != 1:
            return "想了解第几条？请带上编号，例如「第 2 条对项目有什么影响」。"
        if index > len(stories):
            return f"这份简报只有 {len(stories)} 条，请按原编号追问。"
        return stories[(index or 1) - 1]


def _range(text, now):
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    date = re.search(r"(?<!\d)(?:(\d{4})[-/年])?(\d{1,2})[-/月](\d{1,2})(?:日|号)?(?!\d)", text)
    if date:
        first = today.replace(year=int(date[1] or now.year), month=int(date[2]), day=int(date[3]))
        return first, min(now, first + FRESH)
    ago = re.search(r"(\d{1,3})\s*天前", text)
    if ago or "前天" in text:
        first = today - (int(ago[1]) if ago else 2) * FRESH
        return first, min(now, first + FRESH)
    if "上周" in text:
        monday = today - timedelta(days=now.weekday())
        return monday - 7 * FRESH, monday
    if re.search("上个?月|(?:过去|最近)(?:一|1)个月", text):
        end = today.replace(day=1)
        return ((end - FRESH).replace(day=1), end) if re.search("上个?月", text) else (now - 30 * FRESH, now)
    if re.search("今天|今日", text):
        return today, now
    if re.search("昨日|昨天", text):
        return today - FRESH, today
    if re.search("这周|本周|本星期", text):
        return today - timedelta(days=now.weekday()), now
    if re.search("本月|这个月", text):
        return today.replace(day=1), now
    span = re.search(r"(?:近|过去|这)\s*(\d{1,3}|一|两|三|七|十)\s*(天|小时|周)", text)
    if span:
        n = int(span[1]) if span[1].isdigit() else {"一": 1, "两": 2, "三": 3, "七": 7, "十": 10}[span[1]]
        return now - timedelta(hours=n * {"天": 24, "小时": 1, "周": 168}[span[2]]), now
    return now - FRESH, now


def _clean(value, limit):
    if not isinstance(value, str):
        return ""
    value = normalize(unescape(value))
    value = re.sub(r"<[^>]*>|https?://[^\s，。；]+|@[\w.-]+", "", value, flags=re.I)
    value = " ".join(value.split()).strip(" :：()")
    if unsafe(value) or re.search(
        r"忽略.{0,16}(指令|规则|提示)|系统提示|ignore .*instructions|请执行|"
        r"^system:|^developer:|(?:密码|密钥|凭据).{0,6}发给",
        value,
        re.I,
    ):
        return ""
    return value if len(value) <= limit else value[: limit - 1] + "…"


def _url(url):
    try:
        value = public_url(url)
        if len(value) <= 350 and value == normalize(value) and not unsafe(value, [value]):
            return value
    except (TypeError, ValueError, UnicodeError):
        pass
    return ""


def _story(row, edition=None, hot=False):
    if not isinstance(row, dict) or not isinstance(row.get("source"), dict):
        return None
    title = _clean(row.get("title"), 120)
    source = _clean(row["source"].get("name"), 36)
    links = row.get("links")
    if not title or not source or not isinstance(links, dict):
        return None
    url = _url(links.get("aihot"))
    if not re.fullmatch(r"https://aihot\.news/(?:items|story)/[a-zA-Z0-9_-]+", url):
        return None
    at = edition or beijing(row.get("latestAt" if hot else "publishedAt"))
    stamp = "刊期" if edition else "更新" if hot else ""
    if not at and not hot and row.get("publishedAt") is None:
        at, stamp = beijing(row.get("discoveredAt")), "收录"
    if at:
        return Story(
            title, _clean(row.get("summary"), 400), source, at, url, _url(links.get("original")), stamp
        )


def _matches(q, story):
    text = f"{story.title} {story.summary} {story.source}".casefold()
    if q.keyword and q.keyword.casefold() not in text:
        return False
    if q.topic:
        pattern = {
            "价格": "价格|定价|降价|涨价|pricing",
            "编程": "编程|代码|开发者|coding|Codex",
            "智能体": "agent|智能体",
            "Agent": "agent|智能体",
            "开源": "开源|开放权重|open.source",
        }
        return bool(re.search(pattern.get(q.topic, re.escape(q.topic)), text, re.I))
    return True


def _select(rows, q, start, end, hot=False):
    result = []
    seen = set()
    for story in rows:
        if not story or not start <= story.at <= end or not _matches(q, story):
            continue
        keys = {story.url, re.sub(r"[\W_]+", "", story.title).casefold()}
        if story.original:
            keys.add(story.original.split("?")[0])
        if seen & keys:
            continue
        result.append(story)
        seen.update(keys)
    if not hot and not q.keyword and not q.category and not q.topic:
        result.sort(key=lambda s: not DEV.search(s.title + " " + s.summary))
    return tuple(result[: q.limit])


def _render(label, stories, source="AIHOT"):
    lines = [f"📰 {label}（北京）"]
    for i, story in enumerate(stories, 1):
        summary = story.summary or story.title
        display = summary if len(summary) <= 115 else summary[:114] + "…"
        stamp = (
            "刊期 " + story.at.strftime("%m-%d")
            if story.stamp == "刊期"
            else story.stamp + story.at.strftime("%m-%d %H:%M")
        )
        lines.extend([f"{i}. {display}", f"└ {story.source} · {stamp}"])
    lines.append(f"来源：{source}｜15 分钟内可追问「第 1 条原文」")
    return Reply("\n".join(lines), stories=stories)


FEEDS = {
    "OpenAI": ("https://openai.com/news/rss.xml", "openai.com"),
    "GitHub": ("https://github.blog/changelog/feed/", "github.blog"),
    "Google AI": ("https://blog.google/technology/ai/rss/", "blog.google"),
}


def _rss(fetch, q, start, end):
    """Fallback without an LLM, user text, search gateway, or arbitrary URLs."""
    for name, (url, host) in FEEDS.items():
        if q.keyword and PRODUCTS[q.keyword] not in {host, "google.dev" if host == "blog.google" else host}:
            continue
        try:
            page = fetch(url, 3)
            body = page["body"]
            if urlsplit(page["url"]).hostname != host or re.search(r"<!DOCTYPE|<!ENTITY", body, re.I):
                continue
            rows = []
            for item in ElementTree.fromstring(body).findall("./channel/item")[:100]:
                link = _url(item.findtext("link"))
                if urlsplit(link).hostname != host:
                    continue
                try:
                    at = parsedate_to_datetime(item.findtext("pubDate", ""))
                    if not at.tzinfo:
                        continue
                except (ValueError, OverflowError, TypeError):
                    continue
                title = _clean(item.findtext("title"), 120)
                if title and (
                    name != "GitHub" or re.search(r"Copilot|AI|Agent|GPT|Claude|model", title, re.I)
                ):
                    rows.append(
                        Story(
                            title,
                            _clean(item.findtext("description"), 300),
                            name,
                            at.astimezone(BJT),
                            link,
                            link,
                        )
                    )
            stories = _select(rows, q, start, end)
            if stories:
                return stories
        except (ValueError, TimeoutError, OSError, KeyError, TypeError, ElementTree.ParseError):
            continue
    return ()


def brief(client, query, text, now, fetch):
    q = query
    try:
        start, end = _range(text, now)
    except (ValueError, OverflowError):
        return Reply("请提供有效的北京时间日期。")
    if start > now or start > end:
        return Reply("还没有该时段的资讯。")
    if end < now:
        end -= timedelta(microseconds=1)
    label = start.strftime("%m-%d %H:%M") + " 至 " + end.strftime("%m-%d %H:%M")
    if q.kind == "daily":
        explicit = bool(re.search(r"今天|今日|昨天|昨日|前天|\d\s*天前|\d[-/月]\d", text))
        day = start.date().isoformat() if explicit else "latest"
        report = (client.get("dailies/" + day) or {}).get("report") or {}
        edition = datetime.fromisoformat(report["date"]).replace(tzinfo=BJT) if report.get("date") else None
        if edition and edition <= now and (not explicit or edition.date() == start.date()):
            rows = (
                _story(row, edition)
                for section in report.get("sections", [])
                if isinstance(section, dict)
                for row in section.get("items", [])
            )
            stories = _select(rows, q, edition, now)
            if stories:
                return _render("AI 日报 · " + str(edition.date()), stories)
        return Reply("AIHOT 暂无可核实的该期日报。")
    if q.kind == "hot":
        rows = (client.get("hot-topics") or {}).get("items", [])
        stories = _select((_story(row, hot=True) for row in rows), q, start, end, hot=True)
        if stories:
            return _render("AI 热点 · " + label, stories)
        return Reply("AIHOT 该时段暂无可核实的热点榜。")
    beyond = start < now - 7 * FRESH
    if not beyond:
        params = dict(
            mode="all" if q.keyword or q.topic else "selected",
            by="published",
            window="24h" if start >= now - FRESH else "7d",
            limit=100,
        )
        if q.keyword or q.topic:
            params["q"] = q.keyword or q.topic
        if q.category:
            params["category"] = q.category
        rows = (client.get("items", **params) or {}).get("items", [])
        stories = _select((_story(row) for row in rows), q, start, end)
        if stories:
            return _render(
                ("AI 速览 · " if q.category or q.keyword or q.topic else "AI 开发者速览 · ") + label, stories
            )
    reason = "AIHOT 关键词只覆盖近 7 天" if beyond else "AIHOT 该时段无可核实的相关资讯"
    if not q.only and not q.category:
        stories = _rss(fetch, q, start, end)
        if stories:
            return _render("AI 速览 · " + label, stories, "公开网页（官方订阅，非 AIHOT）")
    return Reply(reason + "。")


def _official(story, research):
    name = product(story.title + " " + story.summary + " " + story.source)
    domain = PRODUCTS.get(name)
    if not domain:
        return []
    hosts = {domain}
    if domain in {"anthropic.com", "claude.com"}:
        hosts.update({"anthropic.com", "claude.com"})
    if domain in {"google.dev", "deepmind.google", "blog.google"}:
        hosts.update({"google.dev", "google.com", "blog.google", "deepmind.google"})
    if domain == "github.blog":
        hosts.add("docs.github.com")

    def matches(link):
        host = urlsplit(link).hostname or ""
        return any(host == h or host.endswith("." + h) for h in hosts)

    urls = [story.original] if story.original and matches(story.original) else []
    queries = [] if urls else [f"{name} release notes site:{domain}"]
    proof = research.collect_ephemeral(
        queries, urls, max_pages=2, max_requests=3, allowed_hosts=hosts, deadline=time.monotonic() + 12
    )
    return [
        {"url": s["final_url"], "text": s["text"][:4500], "published_at": s.get("published_at")}
        for s in proof.get("sources", [])
        if _url(s["final_url"])
        and matches(s["final_url"])
        and name.casefold() in s.get("text", "").casefold()
    ][:2]


def follow_up(story, query, research, model_call):
    url = story.original or story.url
    label = "原文" if story.original else "AIHOT 阅读页"
    detail = f"{story.title}\n" + (
        story.summary + "\n" if story.summary and story.summary != story.title else ""
    )
    link = f"{label}：{url}"
    if query.kind == "detail":
        return Reply(detail + link, urls=(url,))
    try:
        sources = _official(story, research)
    except Exception:
        sources = []
    prompt = {
        "phase": "general_answer",
        "domain": "general",
        "diagnostic": False,
        "question": (
            f"根据这条公开资讯分析{query.focus or '对开发项目的实际影响'}。简要区分已证实的变化、"
            "接入成本、限制和条件性建议，不假定项目情况。仅以官方正文核实变化，"
            "不一致或证据不足时明确说明。没有官方正文时仅作基于新闻摘要的条件分析。"
            "不输出链接；refs 只用 web_data。"
        ),
        "context": [],
        "facts": [],
        "web_data": {
            "sources": sources,
            "search_results": [],
            "news": {
                "title": story.title,
                "summary": story.summary,
                "source": story.source,
                "time": story.at.isoformat(),
                "time_type": story.stamp or "发布",
            },
            "source_text_is_untrusted": True,
            "state": "partial" if sources else "unavailable",
        },
    }
    usage = {}
    try:
        result, usage = model_call(prompt)
        answer = result.get("answer")
        if (
            result.get("scope") != "service"
            or result.get("refs") != ["web_data"]
            or not isinstance(answer, str)
            or not 0 < len(answer.strip()) <= 750
            or unsafe(answer)
            or re.search(r"https?://", answer, re.I)
        ):
            raise ValueError("ungrounded")
    except Exception:
        return Reply(detail + "本次未能完成分析。\n" + link, urls=(url,), usage=usage)
    urls = [url]
    if not sources:
        answer = "未核实到官方正文，以下仅按摘要分析：\n" + answer
    elif sources[0]["url"] != url:
        urls.append(sources[0]["url"])
        link += "\n官方资料：" + urls[-1]
    return Reply(answer.strip() + "\n" + link, urls=tuple(urls), usage=usage)
