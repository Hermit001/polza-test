"""
Проверка названий компаний по самим сайтам.

Зачем нужен. В посевной список названия попали из поисковой выдачи и из доменов,
и часть оказалась выдуманной: spets.ru это ГК «Спецобъединение», а не «Спец.ру».
Название, взятое из головы, попадает в обращение письма, и получатель это видит
сразу. Поэтому названия проверяются по странице, а не по домену.

Что делает: достаёт из сохранённой страницы юридическое название вида
ООО «Ромашка», бренд из og:site_name и хвост заголовка, после чего сравнивает
с тем, что стоит в списке.

Запуск:
    python verify_names.py --input data/checked.csv --output data/names_check.csv
"""

import argparse
import hashlib
import re
from pathlib import Path

from webtools import normalize_url, read_csv, write_csv

# ООО «Ромашка», АО "Ромашка", ГК «Ромашка», ПАО Ромашка
LEGAL_RE = re.compile(
    r"\b(ООО|АО|ЗАО|ПАО|ОАО|ГК|НПО|НПП|ТПК|ПКФ|МНКП)\s*[«\"']([^»\"'<>]{2,45})[»\"']"
)
OG_SITE_RE = re.compile(r'property=["\']og:site_name["\']\s+content=["\']([^"\']{2,60})["\']', re.I)
TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.S | re.I)


def cached_html(url):
    path = Path("cache") / (hashlib.sha256(normalize_url(url).encode()).hexdigest()[:20] + ".html")
    return path.read_text(encoding="utf-8", errors="ignore") if path.exists() else ""


def brand_from_title(html):
    """Название бренда обычно стоит в конце заголовка после разделителя."""
    match = TITLE_RE.search(html)
    if not match:
        return ""
    title = re.sub(r"\s+", " ", match.group(1)).strip()
    parts = re.split(r"\s*[|—–]\s*", title)
    tail = parts[-1].strip() if len(parts) > 1 else ""
    # Хвост длиннее пяти слов это уже не название, а часть фразы.
    return tail if tail and len(tail.split()) <= 5 else ""


def owner_zone(html):
    """
    Возвращает те куски страницы, где стоит владелец сайта, а не его клиенты.

    Юридическое название владельца почти всегда лежит рядом с ИНН, ОГРН
    или знаком копирайта, либо просто в подвале. Названия клиентов и партнёров
    рассыпаны по середине страницы. Без такого ограничения проверка выдаёт
    «ПАО НЛМК» как владельца сайта подрядчика, который этот НЛМК обслуживает.
    """
    zones = []
    for marker in ("ИНН", "ОГРН", "©", "&copy;", "Все права защищены"):
        for match in re.finditer(re.escape(marker), html):
            start = max(0, match.start() - 400)
            zones.append(html[start: match.start() + 400])
    # Подвал как запасной вариант: последние 12 процентов разметки.
    zones.append(html[int(len(html) * 0.88):])
    return "\n".join(zones)


def names_from_page(html):
    """Возвращает все кандидатуры названия, найденные на странице."""
    found = []
    # Сначала владелец из подвала, потом всё остальное.
    for source in (owner_zone(html), html):
        for prefix, name in LEGAL_RE.findall(source):
            candidate = "{} «{}»".format(prefix, name.strip())
            if candidate not in found:
                found.append(candidate)

    og = OG_SITE_RE.search(html)
    if og and og.group(1).strip() not in found:
        found.append(og.group(1).strip())

    brand = brand_from_title(html)
    if brand and brand not in found:
        found.append(brand)

    return found


def looks_same(seed_name, candidates):
    """
    Совпадает ли название из списка хотя бы с одним кандидатом с сайта.
    Сравниваем по буквам в нижнем регистре: «ТПК Максимум» и «ООО «Максимум»»
    это одна компания, а «Спец.ру» и «Спецобъединение» разные.
    """
    def core(text):
        return re.sub(r"[^а-яёa-z]", "", text.lower())

    seed = core(seed_name)
    if not seed:
        return False
    for candidate in candidates:
        c = core(candidate)
        if not c:
            continue
        if seed in c or c in seed:
            return True
    return False


def main():
    parser = argparse.ArgumentParser(description="Сверка названий компаний с их сайтами")
    parser.add_argument("--input", default="data/checked.csv")
    parser.add_argument("--output", default="data/names_check.csv")
    args = parser.parse_args()

    rows = read_csv(args.input)
    out = []
    mismatches = 0

    for row in rows:
        html = cached_html(row.get("website", ""))
        candidates = names_from_page(html) if html else []
        same = looks_same(row.get("company", ""), candidates)
        if html and candidates and not same:
            mismatches += 1

        out.append({
            "company": row.get("company", ""),
            "website": row.get("website", ""),
            "names_on_site": " | ".join(candidates[:4]),
            "verdict": ("совпало" if same else "не совпало") if candidates else
                       ("страницы нет в кэше" if not html else "название на странице не найдено"),
        })
        print("{:34} {:12} {}".format(
            row.get("company", "")[:34],
            "совпало" if same else "НЕ СОВПАЛО" if candidates else "нет данных",
            " | ".join(candidates[:2])[:70],
        ))

    write_csv(args.output, out)
    print("\nРасхождений: {} из {}".format(mismatches, len(rows)))


if __name__ == "__main__":
    main()
