"""
Шаг 1. Сбор контактов с сайтов компаний.

На входе CSV с колонками company и website.
На выходе тот же список плюс email, тип адреса, ФИО и должность контактного лица
(если удалось найти) и ссылки на страницы, откуда всё это взято.

Логика в двух проходах, потому что почта и люди на сайтах лежат в разных местах:
  1) ищем email на страницах контактов и на главной;
  2) отдельно ищем ФИО с должностью на страницах контактов, команды и «о компании».

Имя и почта могут прийти с разных страниц. Это нормально и честнее, чем
склеивать несуществующий адрес из фамилии и домена.

Запуск:
    python collect.py --input data/seed.csv --output data/collected.csv --limit 5
"""

import argparse
import re
from urllib.parse import urlparse

from webtools import fetch, visible_text, find_links, read_csv, write_csv, domain_of

# Слова, по которым ищем ссылки на нужные разделы.
LINK_KEYWORDS = ["contact", "kontakt", "about", "o-kompanii", "o-nas", "company",
                 "team", "komanda", "rukovodstvo"]

# Разделы, которые считаем целевыми. Проверяем совпадение целого куска адреса,
# а не вхождение подстроки: иначе страница /page/books_about попадает в «о компании».
TARGET_SEGMENTS = {
    "contacts", "contact", "kontakty", "kontakt", "kontakti",
    "about", "about-us", "o-kompanii", "o-nas", "company",
    "team", "komanda", "rukovodstvo", "staff",
}

# Типовые пути на случай, если ссылок на странице не нашлось.
FALLBACK_PATHS = ["/contacts/", "/contact/", "/kontakty/", "/about/", "/o-kompanii/", "/team/"]

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")

# Адреса, которые не являются контактами компании.
JUNK_PARTS = ("example.com", "sentry.io", "wixpress", "@2x", ".png", ".jpg", ".webp",
              ".gif", ".svg", "@sentry", "domain.com")

# Заведомо общие ящики. Проверяется начало адреса.
GENERIC_PREFIXES = (
    "info", "sales", "office", "mail", "contact", "support", "hello", "zakaz",
    "shop", "market", "admin", "help", "post", "reklama", "pr", "hr", "job",
    "order", "service", "client", "opt", "sklad", "buh", "secretar", "noreply",
)

# Слова, которые встречаются внутри адреса и выдают ящик отдела, а не человека.
# Проверяются все части адреса, разделённые точкой, дефисом или подчёркиванием:
# без этого rec-knigi@ выглядит как имя с фамилией и попадает в «личные».
GENERIC_WORDS = {
    "info", "sales", "mail", "post", "office", "contact", "contacts", "support",
    "help", "admin", "adm", "order", "orders", "zakaz", "shop", "magazin", "mag",
    "market", "opt", "sklad", "buh", "hr", "job", "jobs", "pr", "press", "news",
    "reklama", "rec", "ad", "ads", "knigi", "book", "books", "podpiska", "dostavka",
    "service", "servis", "client", "clients", "secretar", "reception", "web", "site",
    "noreply", "no", "reply", "test", "team", "all", "director", "dir", "manager",
    # добавлено после первого прогона по реальным сайтам
    "llc", "ltd", "ooo", "zao", "pao", "inbox", "sale", "sell", "trans", "asu",
    "laser", "lazer", "zavod", "group", "gk", "corp", "company",
}

# Похоже на личный адрес: a.ivanov, ivanov.a, ivan.petrov, i_petrov.
PERSONAL_PATTERNS = (
    re.compile(r"^[a-z]{1,2}[._\-][a-z]{3,}$"),
    re.compile(r"^[a-z]{3,}[._\-][a-z]{1,2}$"),
    re.compile(r"^[a-z]{3,}[._\-][a-z]{3,}$"),
)

# ФИО: Иванов Иван Иванович или Иван Иванов.
NAME_RE = re.compile(r"\b([А-ЯЁ][а-яё]{2,})\s+([А-ЯЁ][а-яё]{2,})(?:\s+([А-ЯЁ][а-яё]{2,}))?\b")

# Слова, которые ловятся регуляркой ФИО, но именами не являются.
NOT_A_NAME = {
    "Общество", "Ограниченной", "Компания", "Группа", "Торговый", "Научно", "Наши",
    "Производственный", "Главная", "Личный", "Обратная", "Все", "Политика",
    "Согласие", "Пользовательское", "Условия", "Адрес", "Телефон", "Режим",
    "Отдел", "Служба", "Санкт", "Нижний", "Ростов", "Российская", "Москва",
    # добавлено после первого прогона: это названия организаций и наград,
    # а не люди. «Сбер Банк» и «Лидеров России» регулярка читала как ФИО.
    "Сбер", "Банк", "Банка", "Лидеров", "Лидер", "России", "Россия", "Групп",
    "Холдинг", "Центр", "Институт", "Университет", "Завод", "Фонд", "Союз",
    "Ассоциация", "Премия", "Конкурс", "Рейтинг", "Клуб", "Проект", "Портал",
    "Партнёр", "Партнер", "Клиент", "Заказчик", "Решения", "Системы", "Технологии",
    "Российской", "Федерации", "Федерация", "Министерство", "Правительство",
    "Комитет", "Палата", "Агентство", "Управление", "Департамент", "Аккредитация",
}

# Должности по убыванию ценности для холодной рассылки: сначала те, кто решает по деньгам.
ROLE_PRIORITY = [
    (3, ["коммерческий директор", "директор по продажам", "руководитель отдела продаж",
         "начальник отдела продаж", "директор по маркетингу"]),
    (2, ["генеральный директор", "основатель", "собственник", "учредитель", "директор"]),
    (1, ["руководитель", "начальник отдела", "менеджер по продажам", "заместитель"]),
]


def classify_email(email):
    """
    Личный адрес или общий ящик. По умолчанию считаем общим:
    ошибиться в сторону «общий» безопаснее, чем назвать личным ящик отдела.
    """
    local = email.split("@")[0].lower()
    if local.startswith(GENERIC_PREFIXES):
        return "общий"
    # Разбиваем адрес на части и проверяем каждую: если хотя бы одна это
    # служебное слово, перед нами ящик отдела, даже если форма похожа на ФИО.
    parts = re.split(r"[._\-]+", local)
    if any(part in GENERIC_WORDS for part in parts):
        return "общий"
    if any(pattern.match(local) for pattern in PERSONAL_PATTERNS):
        return "личный"
    return "общий"


def is_target_page(url):
    """Относится ли адрес к разделу контактов, команды или «о компании»."""
    segments = [s.lower() for s in urlparse(url).path.strip("/").split("/") if s]
    return any(segment in TARGET_SEGMENTS for segment in segments)


def extract_emails(html, site_domain):
    """
    Собирает email со страницы. Сначала отдаёт адреса на домене компании:
    контакт на своём домене надёжнее случайно попавшего чужого.
    """
    found = []
    for email in EMAIL_RE.findall(html or ""):
        email = email.strip(".,;:()<>\"'").lower()
        # В вёрстке перед адресом часто остаётся мусор: пробел в виде %20,
        # неразрывный пробел, кавычки. Регулярка забирает его вместе с адресом.
        for garbage in ("%20", "%c2%a0", "&nbsp;", "\\", "u003e"):
            email = email.replace(garbage, "")
        email = email.lstrip("._-")
        if any(part in email for part in JUNK_PARTS):
            continue
        if "@" not in email or email.startswith("@"):
            continue
        if email not in found:
            found.append(email)
    own = [e for e in found if site_domain and site_domain in domain_of(e)]
    return own + [e for e in found if e not in own]


# Слова из названий должностей. Регулярка ФИО ловит их как имена
# («Коммерческий Директор» выглядит как «Фамилия Имя»), поэтому отсекаем отдельно.
ROLE_TOKENS = {
    word.lower()
    for _, roles in ROLE_PRIORITY
    for role in roles
    for word in role.split()
}
ROLE_TOKENS |= {"контакты", "команда", "руководство", "сотрудники", "отдел", "продаж",
                "департамент", "служба", "приемная", "приёмная"}


def clean_name(match):
    """Собирает ФИО из совпадения регулярки. Пустая строка, если это не имя."""
    parts = [p for p in match.groups() if p]
    if not parts:
        return ""
    for part in parts:
        if part in NOT_A_NAME or part.lower() in ROLE_TOKENS:
            return ""
    return " ".join(parts)


def line_has_name(lines, index):
    """Есть ли в строке по этому номеру похожее на ФИО."""
    if index < 0 or index >= len(lines):
        return False
    return any(clean_name(m) for m in NAME_RE.finditer(lines[index]))


def detect_layout(lines, role_indexes):
    """
    Определяет, как на этой странице устроены карточки людей:
    имя под должностью или над ней.

    Оба варианта встречаются одинаково часто, и по одной карточке
    отличить их нельзя. Но на странице карточек обычно несколько,
    и они свёрстаны одинаково, поэтому считаем, какой порядок
    встречается чаще, и применяем его ко всей странице.
    """
    above = sum(1 for i in role_indexes if line_has_name(lines, i - 1))
    below = sum(1 for i in role_indexes if line_has_name(lines, i + 1))
    return "above" if above > below else "below"


def find_name_near(lines, index, layout="below"):
    """
    Ищет ФИО вокруг строки с должностью.
    Сначала смотрим саму строку, потом сторону, определённую по раскладке страницы.
    """
    nearer = lines[index + 1: index + 4]
    further = lines[max(0, index - 3): index][::-1]
    if layout == "above":
        nearer, further = further, nearer

    for window in ([lines[index]], nearer, further):
        for line in window:
            for match in NAME_RE.finditer(line):
                name = clean_name(match)
                if name:
                    return name
    return ""


def extract_people(text):
    """
    Ищет пары «должность и ФИО» в тексте страницы.
    Возвращает список (приоритет, должность, ФИО), самая весомая должность первой.
    Одно и то же имя не приписывается двум должностям.
    """
    lines = [line.strip() for line in (text or "").split("\n") if line.strip()]
    people = []
    used_names = set()

    # Сначала находим все строки с должностями, чтобы понять раскладку страницы.
    all_roles = [r for _, roles in ROLE_PRIORITY for r in roles]
    role_indexes = [i for i, line in enumerate(lines)
                    if any(r in line.lower() for r in all_roles)]
    layout = detect_layout(lines, role_indexes)

    for index, line in enumerate(lines):
        lowered = line.lower()
        for priority, roles in ROLE_PRIORITY:
            role = next((r for r in roles if r in lowered), None)
            if not role:
                continue
            name = find_name_near(lines, index, layout)
            if name and name not in used_names:
                used_names.add(name)
                people.append((priority, role, name))
            break

    people.sort(key=lambda item: -item[0])
    return people


def add_note(result, text):
    """Дописывает пометку, не затирая уже накопленные."""
    existing = result.get("notes", "")
    result["notes"] = (existing + "; " + text).strip("; ") if existing else text


def scan_pages(pages, home, website, site_domain):
    """
    Обходит переданные страницы и собирает с них адреса и людей.
    Возвращает список пар (email, страница) и лучшего найденного человека.
    """
    emails = []
    best_person = None

    for page in pages:
        html = home if page.rstrip("/") == website.rstrip("/") else fetch(page)
        if not html:
            continue
        text = visible_text(html, limit=25000)

        for email in extract_emails(html, site_domain):
            if email not in [e for e, _ in emails]:
                emails.append((email, page))

        for person in extract_people(text):
            if best_person is None or person[0] > best_person[0][0]:
                best_person = (person, page)

        # Если уже есть личный адрес и человек с весомой должностью, дальше не ходим.
        if best_person and best_person[0][0] >= 3 and \
                any(classify_email(e) == "личный" for e, _ in emails):
            break

    return emails, best_person


def collect_one(company, website):
    """Обходит сайт одной компании и возвращает одну строку результата."""
    result = {
        "company": company,
        "website": website,
        "email": "",
        "email_type": "",
        "contact_name": "",
        "contact_position": "",
        "email_source": "",
        "name_source": "",
        "notes": "",
    }

    home = fetch(website)
    if not home:
        add_note(result, "сайт не открылся")
        return result

    site_domain = domain_of(website)
    links = find_links(home, website, LINK_KEYWORDS)
    fallbacks = [website.rstrip("/") + path for path in FALLBACK_PATHS]

    # Первый круг: разделы контактов, команды и «о компании» плюс главная.
    # Адрес с такой страницы почти всегда рабочий, а не случайно попавший в текст.
    strict = [u for u in links if is_target_page(u)]
    tier_one = list(dict.fromkeys(strict + fallbacks + [website]))
    all_emails, best_person = scan_pages(tier_one, home, website, site_domain)

    # Второй круг только если в первом пусто. Сюда попадают страницы,
    # которые по адресу на раздел контактов не похожи, но ссылка на них
    # нашлась по ключевому слову. Так мы не теряем сайты с нестандартной структурой.
    if not all_emails:
        loose = [u for u in links if not is_target_page(u)][:5]
        extra_emails, extra_person = scan_pages(loose, home, website, site_domain)
        if extra_emails:
            all_emails = extra_emails
            add_note(result, "адрес найден вне раздела контактов, проверить вручную")
        if best_person is None:
            best_person = extra_person

    if not all_emails:
        add_note(result, "email на сайте не найден")
    else:
        # Порядок важен: адрес на домене компании важнее, чем «личный».
        # Личный адрес на чужом домене это письмо не в ту компанию.
        all_emails.sort(key=lambda pair: (
            0 if site_domain and site_domain in domain_of(pair[0]) else 1,
            0 if classify_email(pair[0]) == "личный" else 1,
        ))
        email, page = all_emails[0]
        result["email"] = email
        result["email_type"] = classify_email(email)
        result["email_source"] = page
        if site_domain and site_domain not in domain_of(email):
            add_note(result, "домен адреса не совпадает с сайтом, проверить вручную")
        if len(all_emails) > 1:
            add_note(result, "другие адреса: " + ", ".join(e for e, _ in all_emails[1:4]))

    if best_person:
        (_, role, name), page = best_person
        result["contact_name"] = name
        result["contact_position"] = role
        result["name_source"] = page
        if result["email_type"] == "общий":
            add_note(result, "имя и адрес с разных страниц, адрес общий")

    return result


def main():
    parser = argparse.ArgumentParser(description="Сбор контактов с сайтов компаний")
    parser.add_argument("--input", default="data/seed.csv")
    parser.add_argument("--output", default="data/collected.csv")
    parser.add_argument("--limit", type=int, default=0, help="обработать только N первых строк")
    args = parser.parse_args()

    rows = read_csv(args.input)
    if args.limit:
        rows = rows[: args.limit]

    out = []
    for i, row in enumerate(rows, 1):
        company = (row.get("company") or "").strip()
        website = (row.get("website") or "").strip()
        print("[{}/{}] {}".format(i, len(rows), company or website))
        collected = collect_one(company, website)
        print("    {} | {} | {}".format(
            collected["email"] or "почты нет",
            collected["email_type"] or "-",
            collected["contact_name"] or "имени нет",
        ))
        out.append({**row, **collected})

    write_csv(args.output, out)

    found = sum(1 for r in out if r["email"])
    personal = sum(1 for r in out if r["email_type"] == "личный")
    named = sum(1 for r in out if r["contact_name"])
    print("\nEmail найден: {} из {}".format(found, len(out)))
    print("Из них личных адресов: {}".format(personal))
    print("Имя контакта определено: {}".format(named))


if __name__ == "__main__":
    main()
