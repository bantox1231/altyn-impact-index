"""Прогон фильтра по размеченному CSV: решение фильтра против разметки."""
import csv

from app.models import NewsItem
from app.scoring.relevance import score_relevance

PATH = "data/testset/to_label.csv"

with open(PATH, encoding="utf-8-sig", newline="") as f:
    rows = list(csv.DictReader(f))

need = hit = labeled = 0
for r in rows:
    item = NewsItem(url=r["id"] or r["title"], source=r["source"], source_type=r["source_type"],
                    title=r["title"], text=r["text_start"], found_by=r["found_by"], lang="ru")
    res = score_relevance(item)
    truth = r["relevance_true"].strip()
    mark = ""
    if truth.isdigit():
        labeled += 1
        mark = "OK " if int(truth) == res.relevance else "ERR"
        if int(truth) >= 2:
            need += 1
            hit += res.relevance > 0
    print(f"{mark:3} true={truth or '-':1} pred={res.relevance} sc={res.score:5.1f} "
          f"{res.confidence:4} {','.join(res.channels)[:28]:28} | {r['source_type'][:7]:7} {r['title'][:60]}")

print(f"\nразмечено: {labeled}; новостей с relevance>=2: {need}; из них пропущено фильтром: {need - hit}")