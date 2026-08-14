"""
Шаг 2. Проверка доменов из email.

Что проверяется:
  1. Есть ли у домена MX-запись, то есть принимает ли он почту в принципе.
  2. Не является ли ящик бесплатным почтовым сервисом.
  3. Совпадает ли домен email с доменом сайта.

Чего проверка НЕ делает: не подтверждает, что конкретный ящик существует.
Для этого нужна проверка на стороне почтового сервера, и её результат
всё равно ненадёжен, потому что многие серверы отвечают одинаково на любой адрес.
Поэтому здесь честный минимум: отсев заведомо мёртвых доменов.

Запуск:
    python check_domains.py --input data/collected.csv --output data/checked.csv
"""

import argparse

import dns.resolver

from webtools import read_csv, write_csv, domain_of

FREE_MAILBOXES = {
    "gmail.com", "yandex.ru", "ya.ru", "mail.ru", "bk.ru", "inbox.ru", "list.ru",
    "rambler.ru", "outlook.com", "hotmail.com", "icloud.com", "yahoo.com",
    "126.com", "163.com", "qq.com", "sina.com", "foxmail.com",
}

_mx_cache = {}


def has_mx(domain: str) -> bool:
    """Есть ли у домена почтовый сервер. Результат кэшируется на время прогона."""
    if not domain:
        return False
    if domain in _mx_cache:
        return _mx_cache[domain]
    try:
        answers = dns.resolver.resolve(domain, "MX", lifetime=6)
        result = len(answers) > 0
    except Exception:
        result = False
    _mx_cache[domain] = result
    return result


def main():
    parser = argparse.ArgumentParser(description="Проверка доменов из email")
    parser.add_argument("--input", default="data/collected.csv")
    parser.add_argument("--output", default="data/checked.csv")
    args = parser.parse_args()

    rows = read_csv(args.input)

    for i, row in enumerate(rows, 1):
        email = (row.get("email") or "").strip().lower()
        site_domain = domain_of(row.get("website", ""))
        mail_domain = domain_of(email)

        row["mx_ok"] = ""
        row["free_mailbox"] = ""
        row["domain_match"] = ""

        if not email:
            print(f"[{i}/{len(rows)}] {row.get('company')}: email пустой")
            continue

        row["mx_ok"] = "да" if has_mx(mail_domain) else "нет"
        row["free_mailbox"] = "да" if mail_domain in FREE_MAILBOXES else ""
        # Домены считаем совпадающими, если один входит в другой:
        # site.com и mail.site.com это одна компания.
        row["domain_match"] = (
            "да" if site_domain and (site_domain in mail_domain or mail_domain in site_domain)
            else "нет"
        )
        print(
            f"[{i}/{len(rows)}] {email}  MX={row['mx_ok']}  "
            f"домен_совпал={row['domain_match']}"
        )

    write_csv(args.output, rows)

    total = sum(1 for r in rows if r.get("email"))
    alive = sum(1 for r in rows if r.get("mx_ok") == "да")
    free = sum(1 for r in rows if r.get("free_mailbox") == "да")
    mismatch = sum(1 for r in rows if r.get("domain_match") == "нет" and r.get("email"))
    print(f"\nАдресов всего: {total}")
    print(f"Домен принимает почту: {alive}")
    print(f"Бесплатных ящиков: {free}")
    print(f"Домен email не совпадает с доменом сайта: {mismatch}")


if __name__ == "__main__":
    main()
