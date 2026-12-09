from app.processing.normalize import normalize_text, tokenize

SAMPLES = [
    "Таласской области",
    "в Таласе",
    "Талас",
    "Кара-Ой",
    "в Кара-Ое",
    "Шумкар-Уя",
    "перевал Тоо-Ашуу закрыт",
    "на перевале Отмок",
    "хвостохранилище",
    "Джеруй",
    "месторождения Джеруй",
    "Альянс Алтын",
    "землетрясение",
    "tailings dam",
    "gold price",
]

for s in SAMPLES:
    print(f"{s!r:35} -> {normalize_text(s)!r:35} tokens={tokenize(s)}")