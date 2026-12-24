"""Conservative rendering of optional Codex announcements, never account receipts."""

from datetime import datetime
import re

from .account_quota import BJT, PLAN_LABELS
from .aihot_client import beijing

AUTHORS = {"thsottiaux", "ajambrosino"}
UNKNOWN = "（本账号是否适用未知）"


def _source(post, stage, now):
    if not isinstance(post, dict) or post.get("stage") != stage:
        return None
    author = str(post.get("author")).lower()
    ident = str(post.get("id"))
    if author not in AUTHORS or not re.fullmatch(r"\d{8,24}", ident):
        return None
    if str(post.get("url")).lower() != f"https://x.com/{author}/status/{ident}":
        return None
    at = beijing(post.get("publishedAt"))
    return at if at and at <= now else None


def _scope(info, plans):
    products = str(info.get("productsZh") or "").lower()
    if products and "codex" not in products:
        return None
    if info.get("scopeKnown") is not True:
        return UNKNOWN
    audience = str(info.get("audienceZh") or info.get("scopeLabel") or "").casefold()
    if re.search(
        r"受影响|部分|曾|已经|使用过|除|仅限于特定|affected|except|eligible|used|some|selected", audience
    ):
        return UNKNOWN
    if re.fullmatch(r"(?:global|everyone|all users|所有用户|全球用户|全部用户|所有账户)", audience):
        return "" if products else UNKNOWN
    known = {p.casefold() for p in plans if p}
    if not known:
        return UNKNOWN
    if re.fullmatch(r"所有付费(?:用户|账户|账号)|paid (?:users|accounts)", audience):
        if known == {"free"}:
            return None
        return "" if products and "free" not in known else UNKNOWN
    tokens = re.findall(
        r"(?<![a-z])(?:free|plus|go|pro(?:\s*(?:100|200|500))?|business|enterprise|edu)(?![a-z])", audience
    )
    if not tokens:
        return UNKNOWN
    names = {re.sub(r"pro\s*(\d+)", r"pro \1", p) for p in tokens}
    included = {plan for plan in known if plan in names or plan.split()[0] in names}
    if not included and len(known) == len(plans):
        return None
    if not products or len(included) != len(plans):
        return UNKNOWN
    return ""


def _schedule(event, now):
    schedule = event.get("schedule")
    if not isinstance(schedule, dict) or event["presentation"].get("timeInferred") is not False:
        return None
    precision = schedule.get("precision")
    start, end = beijing(schedule.get("from")), beijing(schedule.get("through"))
    end = end or (start if precision in {"exact", "approximate"} else None)
    if not end or end <= now or (start and start > end):
        return None
    fmt = "%m-%d %H:%M" if end.year == now.year else "%Y-%m-%d %H:%M"
    if precision == "date" and start:
        # Date-only promises can span two Beijing dates; the times are not promises.
        last = datetime.fromtimestamp(end.timestamp() - 1, BJT) if end > start else end
        return start.strftime("%m-%d") + (
            " 至 " + last.strftime("%m-%d") if last.date() != start.date() else ""
        )
    if precision == "window" and start:
        return start.strftime(fmt) + " 至 " + end.strftime("%H:%M" if end.date() == start.date() else fmt)
    if precision in {"exact", "deadline", "approximate"}:
        return (
            ("约 " if precision == "approximate" else "")
            + end.strftime(fmt)
            + (" 前" if precision == "deadline" else "")
        )
    return None


def _notice(event, now, plans):
    if not isinstance(event, dict) or event.get("withdrawn") or event.get("cancelled"):
        return None
    info = event.get("presentation")
    if not isinstance(info, dict) or info.get("kindExplicit") is not True:
        return None
    suffix = _scope(info, plans)
    posts = event.get("posts")
    if suffix is None or not isinstance(posts, list):
        return None
    if event.get("type") == "direct_reset":
        if event.get("status") != "announced" or info.get("status") != "announced":
            return None
        if event.get("confirmedAt") or not any(_source(post, "预告", now) for post in posts):
            return None
        when = _schedule(event, now)
        if when:
            return "🎉 官方额外重置预告：" + when + suffix
    elif event.get("type") == "reset_credit":
        if (
            event.get("status") != "confirmed"
            or info.get("status") != "confirmed"
            or event.get("confirmationBasis") != "source_post"
        ):
            return None
        confirmed = beijing(event.get("confirmedAt"))
        if not confirmed or confirmed > now or confirmed.date() != now.date():
            return None
        if not any(_source(post, "确认发卡", now) == confirmed for post in posts):
            return None
        if event.get("expiresAt"):
            expires = beijing(event["expiresAt"])
            if not expires or expires <= now:
                return None
        return "🎫 今日官方发放手动重置卡" + (suffix or "（到账以账号为准）")
    return None


def notices(feed, evidence, now):
    if not isinstance(feed, dict) or feed.get("timezone") != "Asia/Shanghai":
        return ""
    if not isinstance(feed.get("events"), list) or feed.get("today") != now.date().isoformat():
        return ""
    monitor = feed.get("monitor")
    checked = beijing(feed.get("checkedAt"))
    if (
        not isinstance(monitor, dict)
        or monitor.get("status") != "healthy"
        or not checked
        or not 0 <= (now - checked).total_seconds() <= 1800
    ):
        return ""
    data = evidence.get("data") or {}
    if evidence.get("state") != "ok" or data.get("status") != "ok":
        return ""
    plans = [
        PLAN_LABELS.get(account.get("plan_code"))
        for account in data.get("accounts", [data])
        if isinstance(account, dict) and account.get("status") == "ok"
    ]
    if not plans:
        return ""
    latest = {}
    for event in feed["events"]:
        if not isinstance(event, dict) or not isinstance(event.get("id"), str):
            continue
        prev = latest.get(event["id"])
        if not prev or str(event.get("updatedAt") or "") > str(prev.get("updatedAt") or ""):
            latest[event["id"]] = event
    lines = {}
    for event in latest.values():
        line = _notice(event, now, plans)
        if line:
            lines.setdefault(event["type"], line)
    return "\n".join(lines[key] for key in ("direct_reset", "reset_credit") if key in lines)
