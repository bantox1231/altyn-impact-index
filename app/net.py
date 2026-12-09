"""Общая HTTP-сессия: User-Agent, таймауты, повторы при временных ошибках."""
from __future__ import annotations

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from .config import settings

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)

_session: requests.Session | None = None


def session() -> requests.Session:
    global _session
    if _session is None:
        s = requests.Session()
        s.headers.update({"User-Agent": USER_AGENT, "Accept-Language": "ru,en;q=0.8"})
        retry = Retry(total=2, backoff_factor=1.0, status_forcelist=(500, 502, 503, 504))
        adapter = HTTPAdapter(max_retries=retry, pool_maxsize=16)
        s.mount("http://", adapter)
        s.mount("https://", adapter)
        _session = s
    return _session


def get(url: str, params: dict | None = None, timeout: int | None = None) -> requests.Response:
    r = session().get(url, params=params, timeout=timeout or settings.http_timeout)
    r.raise_for_status()
    return r
