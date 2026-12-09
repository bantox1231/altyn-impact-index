"""Выборка новостей из архива для ручной разметки (запускать один раз)."""
import csv
import gzip
import json
import random
from collections import defaultdict
from pathlib import Path

SEED = Path("data/seed/news.jsonl.gz")
OUT = Path("data/testset/to_label.csv")
HINT_TOTAL = 70       # сколько новостей с признаками темы
RANDOM_PER_GROUP = 6  # случайных на пару (source_type, source)
MAX_TOTAL = 200

HINTS = [
    "джеруй", "альянс алтын", "талас", "кара-ой", "шумкар", "тоо-ашуу", "отмок",
    "золот", "недр", "лиценз", "землетряс", "сель", "лавин", "перевал",
    "цианид", "хвостохран", "кумтор", "пошлин", "тариф", "электроэнерг",
    "gold", "mining", "tailings",
]

if OUT.exists():
    raise SystemExit(f"{OUT} уже существует. Чтобы не потерять разметку, "
                     "удалите или переименуйте его вручную.")

random.seed(7)
rows = []
with gzip.open(SEED, "rt", encoding="utf-8") as f:
    for line in f:
        r = json.loads(line)
        if r.get("is_primary", 1) in (0, False):
            continue
        rows.append(r)


def haystack(r):
    return f"{r.get('title', '')} {r.get('text', '')[:300]}".lower()


hinted = [r for r in rows if any(h in haystack(r) for h in HINTS)]
random.shuffle(hinted)
picked = hinted[:HINT_TOTAL]
used = {r.get("id") for r in picked}

groups = defaultdict(list)
for r in rows:
    if r.get("id") not in used:
        groups[(r.get("source_type", ""), r.get("source", ""))].append(r)
for _, g in sorted(groups.items()):
    random.shuffle(g)
    picked.extend(g[:RANDOM_PER_GROUP])

random.shuffle(picked)
picked = picked[:MAX_TOTAL]

OUT.parent.mkdir(parents=True, exist_ok=True)
with open(OUT, "w", encoding="utf-8-sig", newline="") as f:
    w = csv.writer(f)
    w.writerow(["id", "source_type", "source", "found_by", "title",
                "text_start", "relevance_true", "channels_true", "note"])
    for r in picked:
        w.writerow([
            r.get("id", ""), r.get("source_type", ""), r.get("source", ""),
            r.get("found_by", ""), r.get("title", ""),
            (r.get("text") or "")[:300].replace("\n", " "), "", "", "",
        ])
print(f"{len(picked)} новостей -> {OUT} (в архиве главных: {len(rows)}, с признаками темы: {len(hinted)})")