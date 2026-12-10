"""Сравнение системы с разметкой тестового набора (ИИ-предразметка и/или ручная).

Эталон: relevance_true / impact_true из to_label.csv, если заполнены (ручная разметка),
иначе relevance_llm / impact_llm из llm_labels.csv (предразметка ИИ).
Система получает те же поля, что видела разметка: заголовок + начало текста.

Запуск: python -m scripts.eval_vs_labels
"""
from __future__ import annotations

import csv
import sys
from collections import defaultdict

from app.models import NewsItem
from app.processing.clean import detect_lang
from app.scoring import score

SRC, LLM = "data/testset/to_label.csv", "data/testset/llm_labels.csv"


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    rows = list(csv.DictReader(open(SRC, encoding="utf-8-sig")))
    llm = {r["id"]: r for r in csv.DictReader(open(LLM, encoding="utf-8-sig"))}
    data = []
    for r in rows:
        human = (r.get("relevance_true") or "").strip()
        lab = llm.get(r["id"])
        if human.isdigit():
            t_rel, t_imp, who = int(human), None, "human"
        elif lab:
            t_rel, t_imp, who = int(lab["relevance_llm"]), int(lab["impact_llm"]), "llm"
        else:
            continue
        text = r["text_start"]
        ev = score(NewsItem(url=r["id"], source=r["source"], source_type=r["source_type"], title=r["title"],
                            text=text, found_by=r["found_by"], lang=detect_lang(f"{r['title']} {text}")))
        data.append(dict(r=r, t_rel=t_rel, t_imp=t_imp, p_rel=ev.relevance, p_imp=ev.impact, who=who,
                         note=(lab or {}).get("note_llm", "")))

    n = len(data)
    sig = [d for d in data if d["t_rel"] >= 2]
    recall = sum(d["p_rel"] >= 1 for d in sig) / max(1, len(sig))
    sys_pos = [d for d in data if d["p_rel"] >= 2]
    precision = sum(d["t_rel"] >= 1 for d in sys_pos) / max(1, len(sys_pos))
    zero_ok = sum((d["t_rel"] == 0) == (d["p_rel"] == 0) for d in data) / n
    within1_rel = sum(abs(d["t_rel"] - d["p_rel"]) <= 1 for d in data) / n

    imp = [d for d in data if d["t_imp"] is not None]
    both = [d for d in imp if d["t_imp"] != 0 or d["p_imp"] != 0]
    sign_ok = sum((d["t_imp"] > 0) == (d["p_imp"] > 0) and (d["t_imp"] < 0) == (d["p_imp"] < 0) for d in both) / max(1, len(both))
    both_nz = [d for d in imp if d["t_imp"] != 0 and d["p_imp"] != 0]
    sign_nz = sum((d["t_imp"] > 0) == (d["p_imp"] > 0) for d in both_nz) / max(1, len(both_nz))
    mae = sum(abs(d["t_imp"] - d["p_imp"]) for d in imp) / max(1, len(imp))
    within1 = sum(abs(d["t_imp"] - d["p_imp"]) <= 1 for d in imp) / max(1, len(imp))
    crit = [d for d in imp if abs(d["t_imp"]) >= 4]
    crit_found = sum(abs(d["p_imp"]) >= 3 and (d["p_imp"] > 0) == (d["t_imp"] > 0) for d in crit)

    print(f"Новостей в наборе: {n} (эталон: {'ручной' if any(d['who']=='human' for d in data) else 'предразметка ИИ'})")
    print(f"Значимых по эталону (релевантность ≥ 2): {len(sig)}; не касаются (0): {sum(d['t_rel']==0 for d in data)}")
    print(f"Фильтр — полнота по значимым: {recall:.0%}; точность (система ≥2 → эталон ≥1): {precision:.0%}")
    print(f"«Касается / не касается» совпадает: {zero_ok:.0%}; релевантность в пределах ±1: {within1_rel:.0%}")
    print(f"Влияние — знак совпадает: {sign_nz:.0%} там, где обе оценки ненулевые ({len(both_nz)}); с учётом нулей {sign_ok:.0%} (из {len(both)})")
    print(f"Влияние — средняя ошибка: {mae:.2f} балла; в пределах ±1: {within1:.0%}")
    print(f"Критичные (|влияние| ≥ 4 по эталону): найдено {crit_found} из {len(crit)}")

    by = defaultdict(lambda: [0, 0])
    for d in sig:
        by[d["r"]["source_type"]][0] += 1
        by[d["r"]["source_type"]][1] += d["p_rel"] >= 1
    print("Полнота по типам источников: " + ", ".join(f"{k} {v[1]}/{v[0]}" for k, v in sorted(by.items())))

    print("\nРасхождения (крупнейшие по влиянию):")
    worst = sorted(imp, key=lambda d: -abs(d["t_imp"] - d["p_imp"]))[:15]
    for d in worst:
        print(f"  эталон {d['t_imp']:+d} / система {d['p_imp']:+d} | {d['r']['title'][:80]} | {d['note']}")
    print("\nПропущенные значимые (система 0):")
    for d in [d for d in sig if d["p_rel"] == 0][:15]:
        print(f"  эталон r{d['t_rel']} {d['t_imp']:+d} | {d['r']['title'][:90]} | {d['note']}")


if __name__ == "__main__":
    main()
