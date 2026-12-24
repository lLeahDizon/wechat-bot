"""Anonymous, bounded AIHOT JSON reader. No background polling or disk cache."""

from collections import OrderedDict, deque
from dataclasses import dataclass
from datetime import datetime
import gzip
import io
import json
import re
import threading
import time
from urllib.parse import urlencode

from .account_quota import BJT
from .public_web import PublicHTTP

HOST = "aihot.news"
RESET_PATH = "codex-resets/recent"
MAX_JSON = 1024 * 1024


def beijing(value):
    if not isinstance(value, str):
        return None
    try:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return stamp.astimezone(BJT) if stamp.tzinfo else None
    except (ValueError, OverflowError):
        return None


@dataclass
class Snapshot:
    data: dict | None
    etag: str
    until: float


class Client:
    def __init__(self, http=None, clock=time.monotonic):
        self.http = http or PublicHTTP()
        self.clock = clock
        self.lock = threading.Lock()
        self.cache = OrderedDict()
        self.calls = deque()
        self.pause = 0

    def get(self, path, **params):
        if not re.fullmatch(
            r"items|hot-topics|dailies/(?:latest|\d{4}-\d{2}-\d{2})|codex-resets/recent", path
        ):
            raise ValueError("unsupported_feed")
        endpoint = "/api/v1/" + path + ("?" + urlencode(sorted(params.items())) if params else "")
        # One in-flight fetch per plugin. Quota replies never wait behind news.
        if not self.lock.acquire(timeout=0.1 if path == RESET_PATH else 1):
            return None
        try:
            now = self.clock()
            old = self.cache.get(endpoint)
            if old and old.until > now:
                return old.data
            while self.calls and self.calls[0] <= now - 3600:
                self.calls.popleft()
            if now < self.pause or len(self.calls) >= 135 or sum(t > now - 60 for t in self.calls) >= 45:
                return None
            self.calls.append(now)
            try:
                entry = self._request(endpoint, old, path == RESET_PATH)
            except Exception:
                # Fail closed: no stale notices, network errors or response text in chat.
                entry = Snapshot(None, "", self.clock() + 60)
            self.cache[endpoint] = entry
            self.cache.move_to_end(endpoint)
            if len(self.cache) > 32:
                self.cache.popitem(last=False)
            return entry.data
        finally:
            self.lock.release()

    def _request(self, endpoint, old, quota):
        deadline = self.clock() + (2 if quota else 4)
        address = self.http.resolve(HOST, deadline - self.clock())
        remaining = deadline - self.clock()
        if remaining <= 0:
            raise TimeoutError
        conn = self.http.connection(HOST, address, remaining)
        try:
            headers = {
                "User-Agent": "aihot-api/2.0.0",
                "Accept-Encoding": "gzip",
                "Accept": "application/json",
            }
            if old and old.etag:
                headers["If-None-Match"] = old.etag
            conn.request("GET", endpoint, headers=headers)
            res = conn.getresponse()
            if res.status in {429, 503, 566, 567}:
                delay = res.getheader("Retry-After", "")
                seconds = int(delay) if re.fullmatch(r"\d{1,7}", delay) else 60
                self.pause = self.clock() + (3600 if res.status in {566, 567} else max(60, seconds))
            age = re.search(r"\bs-maxage=(\d{1,6})\b", res.getheader("Cache-Control", ""))
            ttl = 600 if quota else max(60, int(age[1]) if age else 0)
            if res.status == 304 and old and old.data:
                return Snapshot(old.data, old.etag, self.clock() + ttl)
            if res.status != 200 or res.getheader("Content-Type", "").split(";")[0] != "application/json":
                raise ValueError("feed_unavailable")
            raw = bytearray()
            while len(raw) <= MAX_JSON:
                remaining = deadline - self.clock()
                if remaining <= 0:
                    raise TimeoutError
                if conn.sock:
                    conn.sock.settimeout(remaining)
                part = res.read1(min(65536, MAX_JSON + 1 - len(raw)))
                if not part:
                    break
                raw.extend(part)
            if len(raw) > MAX_JSON:
                raise ValueError("oversize")
            if res.getheader("Content-Encoding", "").lower() == "gzip":
                with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
                    raw = stream.read(MAX_JSON + 1)
            if len(raw) > MAX_JSON:
                raise ValueError("oversize")
            data = json.loads(raw)
            if not isinstance(data, dict) or data.get("schemaVersion") != 1:
                raise ValueError("unknown_schema")
            tag = res.getheader("ETag", "")
            if not re.fullmatch(r'(?:W/)?"[!#-~]{1,150}"', tag):
                tag = ""
            return Snapshot(data, tag, self.clock() + ttl)
        finally:
            conn.close()
