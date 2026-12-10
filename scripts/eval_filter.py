"""Оценка фильтра по размеченному CSV: recall, precision, ошибки.

Запуск: python -m scripts.eval_filter [путь к CSV]
Фильтр «пропускает» новость, если relevance > 0 (серая зона тоже идёт в оценку).
"""
import csv
import re
import sys
from collections import defaultdict

from app.models import NewsItem
from app.scoring.relevance import score_relevance

PATH = sys.argv[1] if len(sys.argv) > 1 else "data/testset/to_label.csv"
KY = re.compile(r"[ңөүҢӨҮ]")


def lang_of(title: str, text: str) -> str:
    return "ky" if KY.search(f"{title} {text}") else "ru"


with open(PATH, encoding="utf-8-sig", newline="") as f:
    rows = list(csv.DictReader(f))

stats = defaultdict(lambda: dict(n=0, need=0, hit=0, passed=0, passed_ok=0, exact=0, within1=0))
missed, false_alarms, confusion = [], [], defaultdict(int)

for r in rows:
    truth = (r.get("relevance_true") or "").strip()
    if not truth.isdigit():
        continue
    truth = int(truth)
    item = NewsItem(url=r["id"] or r["title"], source=r["source"], source_type=r["source_type"],
                    title=r["title"], text=r["text_start"], found_by=r["found_by"],
                    lang=lang_of(r["title"], r["text_start"]))
    res = score_relevance(item)
    pred = res.relevance
    confusion[(truth, pred)] += 1

    for key in (r["source_type"], "ВСЕ"):
        s = stats[key]
        s["n"] += 1
        s["exact"] += truth == pred
        s["within1"] += abs(truth - pred) <= 1
        if truth >= 2:
            s["need"] += 1
            s["hit"] += pred > 0
        if pred > 0:
            s["passed"] += 1
            s["passed_ok"] += truth >= 1

    line = f"true={truth} pred={pred} sc={res.score:4.1f} {res.confidence:4} {','.join(res.channels)[:24]:24} | {r['title'][:70]}"
    if truth >= 2 and pred == 0:
        missed.append(line)
    elif truth == 0 and pred >= 2:
        false_alarms.append(line)

print(f"{'тип':8} {'n':>4} {'recall(>=2)':>12} {'precision(>=1)':>15} {'точно':>7} {'±1':>6}")
for key in sorted(stats, key=lambda k: (k == "ВСЕ", k)):
    s = stats[key]
    rec = f"{s['hit']}/{s['need']}" + (f" {100*s['hit']/s['need']:.0f}%" if s["need"] else "")
    prec = f"{s['passed_ok']}/{s['passed']}" + (f" {100*s['passed_ok']/s['passed']:.0f}%" if s["passed"] else "")
    print(f"{key:8} {s['n']:4} {rec:>12} {prec:>15} {100*s['exact']/s['n']:6.0f}% {100*s['within1']/s['n']:5.0f}%")

print("\nМатрица (строки: разметка, столбцы: фильтр)")
print("      pred0 pred1 pred2 pred3")
for t in range(4):
    print(f"true{t}  " + "  ".join(f"{confusion[(t, p)]:4}" for p in range(4)))

print(f"\nПРОПУЩЕНО (важные, relevance>=2, фильтр поставил 0): {len(missed)}")
print("\n".join(missed))
print(f"\nЛИШНИЕ (разметка 0, фильтр поставил >=2): {len(false_alarms)}")
print("\n".join(false_alarms))