"""Официальные курсы Нацбанка КР (XML). Отдаёт только текущий день — история копится в БД."""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from datetime import datetime
from typing import Iterable

from .. import net
from ..models import Indicator

URL = "https://www.nbkr.kg/XML/daily.xml"


def fetch(days: int = 1) -> Iterable[Indicator]:
    raw = net.get(URL).content.decode("cp1251", errors="replace")
    raw = re.sub(r"^\s*<\?xml[^>]*\?>", "", raw)
    root = ET.fromstring(raw)
    day = datetime.strptime(root.get("Date", ""), "%d.%m.%Y").date().isoformat()
    for cur in root.findall("Currency"):
        code = cur.get("ISOCode")
        try:
            nominal = float((cur.findtext("Nominal") or "1").replace(",", "."))
            value = float((cur.findtext("Value") or "").replace(",", ".")) / nominal
        except ValueError:
            continue
        yield Indicator(series=f"fx_{code}_KGS", ts=day, value=round(value, 4), unit="KGS", source="nbkr")
