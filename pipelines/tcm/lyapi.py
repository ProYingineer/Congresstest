"""Client for LYAPI v2 (https://ly.govapi.tw/v2), the open machine-readable
mirror of 立法院 data maintained by OpenFun. Field names are the Chinese
keys documented in LYAPI's source (libraries/LYAPI/Type/*.php).

Key facts baked in here:
* list endpoints return {"total", "total_page", "page", "limit", <key>: [...]}
* Elasticsearch result window: (page-1)*limit + limit must be <= 10000,
  otherwise HTTP 413 → callers must narrow with filters, not deeper pages.
* filters are passed as Chinese query keys, e.g. ?屆=11&會期=3
* sort syntax: "欄位<" ascending, "欄位>" descending.
"""
from __future__ import annotations

import json
import logging
import time
from typing import Any, Iterator
from urllib.parse import quote, urlencode

import httpx

from .config import settings
from .raw_store import RawStore

log = logging.getLogger(__name__)

ES_WINDOW = 10_000


class LYAPIError(RuntimeError):
    pass


class WindowExceeded(LYAPIError):
    """The query matches more rows than the ES window allows."""


class LYAPI:
    def __init__(self, raw_store: RawStore | None = None, *, base: str | None = None,
                 token: str | None = None, transport: httpx.BaseTransport | None = None,
                 min_interval: float | None = None):
        self.base = (base or settings.lyapi_base).rstrip("/")
        headers = {"User-Agent": "tcm-pipelines/0.1 (+open-source civic data project)"}
        tok = token if token is not None else settings.lyapi_token
        if tok:
            headers["Authorization"] = f"Bearer {tok}"
        self.http = httpx.Client(headers=headers, timeout=60.0, transport=transport,
                                 follow_redirects=True)
        self.raw = raw_store
        self.min_interval = settings.lyapi_min_interval if min_interval is None else min_interval
        self._last = 0.0

    # -- low level -----------------------------------------------------
    def url(self, path: str, params: dict[str, Any] | None = None) -> str:
        path = "/" + "/".join(quote(p, safe="") for p in path.strip("/").split("/"))
        q = urlencode(params or {}, doseq=True)
        return f"{self.base}{path}" + (f"?{q}" if q else "")

    def get(self, path: str, params: dict[str, Any] | None = None) -> dict:
        url = self.url(path, params)
        for attempt in range(8):
            wait = self.min_interval - (time.monotonic() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()
            try:
                r = self.http.get(url)
            except httpx.TransportError as e:
                log.warning("transport error %s (attempt %d): %s", url, attempt + 1, e)
                time.sleep(2 ** attempt)
                continue
            if r.status_code == 413:
                raise WindowExceeded(url)
            if r.status_code in (429, 500, 502, 503, 504):
                retry_after = r.headers.get("Retry-After")
                try:
                    wait = float(retry_after) if retry_after else 0.0
                except ValueError:
                    wait = 0.0
                wait = max(wait, min(120.0, 5.0 * 2 ** attempt))
                log.warning("HTTP %s for %s, waiting %.0fs", r.status_code, url, wait)
                time.sleep(wait)
                # slow down for the rest of the run after being rate limited
                if r.status_code == 429:
                    self.min_interval = min(5.0, max(self.min_interval * 1.5, 1.0))
                continue
            if self.raw is not None:
                self.raw.put("lyapi", url, r.content, r.status_code)
            if r.status_code == 404:
                return {"error": True, "message": "not found"}
            r.raise_for_status()
            return json.loads(r.content)
        raise LYAPIError(f"giving up on {url}")

    # -- list helpers ----------------------------------------------------
    def iter_list(self, endpoint: str, key: str, params: dict[str, Any] | None = None,
                  limit: int = 100, output_fields: list[str] | None = None) -> Iterator[dict]:
        """Yield every item of a list endpoint, page by page.

        Raises WindowExceeded *before* fetching everything if total > 10000,
        so the caller can split the query (by 會期, 會議代碼, ...).
        """
        params = dict(params or {})
        if output_fields:
            # repeatable ?output_fields=X; also makes large fields (e.g. 對照表) appear in list results
            params["output_fields"] = list(output_fields)
        page = 1
        while True:
            data = self.get(endpoint, {**params, "page": page, "limit": limit})
            if data.get("error"):
                raise LYAPIError(f"{endpoint} {params}: {data.get('message')}")
            total = int(data.get("total") or 0)
            if page == 1 and total > ES_WINDOW:
                raise WindowExceeded(f"{endpoint} {params}: total={total}")
            items = data.get(key) or []
            yield from items
            if page >= int(data.get("total_page") or 0) or not items:
                break
            page += 1

    def total(self, endpoint: str, params: dict[str, Any] | None = None) -> int:
        data = self.get(endpoint, {**(params or {}), "limit": 1})
        return int(data.get("total") or 0)

    # -- typed shortcuts ------------------------------------------------
    def legislators(self, term: int) -> Iterator[dict]:
        return self.iter_list("legislators", "legislators", {"屆": term})

    def committees(self) -> Iterator[dict]:
        return self.iter_list("committees", "committees")

    BILL_FIELDS = ["議案編號", "議案名稱", "提案人", "連署人", "議案狀態", "議案流程", "提案日期",
                   "最新進度日期", "會期", "議案類別", "提案來源", "對照表"]
    SPEECH_FIELDS = ["發言編號", "會議代碼", "會議種類", "屆", "會期", "委員會代號", "日期", "順序",
                     "質詢輪次", "發言者", "發言者身分", "區塊種類", "內文", "字數", "來源網址"]

    def bills(self, **filters) -> Iterator[dict]:
        return self.iter_list("bills", "bills", filters, output_fields=self.BILL_FIELDS)

    def bill(self, bill_no: str) -> dict | None:
        d = self.get(f"bill/{bill_no}")
        return None if d.get("error") else d.get("data")

    def meets(self, **filters) -> Iterator[dict]:
        return self.iter_list("meets", "meets", filters)

    def votes(self, **filters) -> Iterator[dict]:
        return self.iter_list("votes", "votes", filters)

    def speeches(self, **filters) -> Iterator[dict]:
        return self.iter_list("speeches", "speeches", filters, output_fields=self.SPEECH_FIELDS)

    def speech(self, speech_id: str) -> dict | None:
        d = self.get(f"speech/{speech_id}")
        return None if d.get("error") else d.get("data")

    # Public, human-facing URLs used as source_url ----------------------
    def api_url(self, path: str) -> str:
        return self.url(path)
