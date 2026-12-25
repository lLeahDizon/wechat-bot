"""Select trusted prompts locally. Never derive a file path from group input."""
import json
import re
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).with_name("rules")
SUBJECTS = {
    "mathematics": r"数学|算术|算式|口算|竖式|分数|周长|面积|应用题|鸡兔|计算题|几何",
    "english": r"英语|英文|单词|四线三格|English",
    "chinese": r"语文|汉字|偏旁|字旁|拼音|组词|成语|古诗",
}
NAMES = {*SUBJECTS, "conversation", "document", "grilling", "monthly", "schema", "retention"}


@lru_cache(maxsize=len(NAMES))
def skill(name):
    if name not in NAMES:
        raise ValueError("Unknown rule")
    text = (ROOT / (name + ".md")).read_text(encoding="utf-8").strip()
    if not text:
        raise ValueError("Empty rule: " + name)
    return text + "\n"


def scenario(context, attachments=False, monthly=False):
    if monthly:
        return skill("document") + skill("mathematics")
    try:
        data = json.loads(context)
    except ValueError:
        data = {}
    if not isinstance(data, dict):
        data = {}
    current = data.get("当前请求", context)
    plan = (data.get("待确认") or {}).get("plan", "")
    text = str(current) + " " + str(plan)
    hits = [k for k, pattern in SUBJECTS.items() if re.search(pattern, text, re.I)]
    if not hits or (attachments and not plan):
        hits = list(SUBJECTS)
    return skill("document") + "".join(skill(k) for k in hits)


def validate():
    for key in NAMES:
        skill(key)


settings = json.loads(skill("retention"))
RECORDS, ATTACHMENTS, TEMPORARY = (settings[k] for k in ("records", "attachments", "temporary"))
if (RECORDS, ATTACHMENTS, TEMPORARY) != (365, 30, 1):
    raise ValueError("unexpected retention")
