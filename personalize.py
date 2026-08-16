"""
Шаг 3. Персонализация.

Скрипт скачивает текст с сайта компании и просит модель написать
1–2 предложения строго по этому тексту.

Главное правило: если конкретных фактов на странице нет, скрипт пишет
НЕТ ДАННЫХ. Пустая ячейка честнее правдоподобной выдумки, а в холодной
рассылке выдуманный факт стоит дороже отсутствующего: получатель видит,
что письмо про него не читали.

Два способа обращения к модели:

  --backend cli  (по умолчанию)
      Вызывает командную строку Claude Code: claude -p "<промпт>".
      Работает на подписке, отдельный API-ключ не нужен.

  --backend api
      Обращается к API напрямую, нужен ANTHROPIC_API_KEY в .env.
      Быстрее на большом объёме, но платно.

Запуск:
    python personalize.py --input data/checked.csv --output data/final.csv --limit 3
"""

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

from webtools import fetch, content_text, find_links, read_csv, write_csv

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass  # .env нужен только для режима api

# Страницы, где обычно есть конкретика: чем занимаются, что нового.
INFO_KEYWORDS = ["about", "o-kompanii", "o-nas", "company", "news", "novosti", "press"]

NO_DATA = "НЕТ ДАННЫХ"

CLI_TIMEOUT = 180     # секунд на один вызов командной строки
CLI_PAUSE = 2.0       # пауза между вызовами

PROMPT = """Ты готовишь одну строку для холодного B2B-письма.

Ниже текст со страниц сайта компании «{company}».

Напиши 1–2 предложения на русском языке: наблюдение о компании, с которого
начнётся письмо.

Что годится как факт: чем компания занимается конкретно, какой продукт делает,
с какого года работает, в каком городе, сколько объектов или клиентов, недавнее
событие или запуск. Годится любая конкретика, привязанная к этой компании.

Что не годится: «динамично развивающаяся компания», «лидер рынка», «широкий
ассортимент», «индивидуальный подход». Это можно сказать про кого угодно.

Правила:
1. Только факты из текста ниже. Ничего от себя.
2. Факт про саму компанию «{company}». На страницах бывают её клиенты, партнёры
   и их адреса. Чужой факт не бери.
3. Не хвали и не продавай. Просто наблюдение.
3а. Пиши В ТРЕТЬЕМ ЛИЦЕ, со стороны. «Компания работает с 2016 года», а не
   «Работаем с 2016 года». На сайте текст написан от лица компании, и его нельзя
   переносить дословно: письмо пишет другой человек, и «мы» в нём означает
   отправителя, а не получателя.
4. Ответ это только сами предложения. Без пояснений, без рассуждений о задании,
   без упоминания файлов.
5. {no_data} возвращай только если в тексте вообще нет описания деятельности,
   одни контакты и меню. Если компания хоть как-то описала, что делает, это факт.

ТЕКСТ САЙТА:
{text}
"""


# --------------------------------------------------------------------------
# Два способа обратиться к модели. Оба возвращают строку ответа
# и бросают исключение при ошибке, чтобы вызывающий код обрабатывал их одинаково.
# --------------------------------------------------------------------------

def make_cli_caller():
    """Проверяет, что команда claude доступна, и возвращает функцию вызова."""
    if not shutil.which("claude"):
        sys.exit(
            "Не найдена команда claude.\n"
            "Проверь в терминале: claude --version\n"
            "Если её нет, поставь Claude Code или запусти с --backend api."
        )

    # Пустая папка для запуска. Claude Code это агент: в рабочем каталоге
    # он видит файлы и может начать их читать вместо ответа на вопрос.
    # На прогоне это дало персонализацию с рассуждением про data/seed.csv.
    sandbox = tempfile.mkdtemp(prefix="claude-run-")

    def call(prompt):
        completed = subprocess.run(
            ["claude", "-p", prompt],
            capture_output=True,
            text=True,
            timeout=CLI_TIMEOUT,
            cwd=sandbox,
        )
        if completed.returncode != 0:
            raise RuntimeError((completed.stderr or "claude вернул ошибку")[:200])
        time.sleep(CLI_PAUSE)
        return completed.stdout.strip()

    return call


def make_api_caller(model):
    """Возвращает функцию вызова через API. Нужен ключ в переменных окружения."""
    try:
        from anthropic import Anthropic
    except ImportError:
        sys.exit("Не установлен пакет anthropic. Выполни: pip install -r requirements.txt")

    key = os.getenv("ANTHROPIC_API_KEY")
    if not key:
        sys.exit("Нет ANTHROPIC_API_KEY. Скопируй .env.example в .env или запусти с --backend cli.")

    client = Anthropic(api_key=key)

    def call(prompt):
        response = client.messages.create(
            model=model,
            max_tokens=200,
            messages=[{"role": "user", "content": prompt}],
        )
        return response.content[0].text.strip()

    return call


# --------------------------------------------------------------------------

def gather_text(website):
    """
    Собирает текст с главной и с одной-двух информационных страниц.
    Возвращает текст и список адресов, откуда он взят.
    """
    home = fetch(website)
    if not home:
        return "", []

    sources = [website]
    chunks = [content_text(home, limit=4500)]

    for link in find_links(home, website, INFO_KEYWORDS)[:2]:
        html = fetch(link)
        if not html:
            continue
        chunk = content_text(html, limit=3000)
        if len(chunk) > 200:
            chunks.append(chunk)
            sources.append(link)

    return "\n\n".join(chunks), sources


def personalize_one(call_model, company, website, debug=False):
    result = {"personalization": "", "personalization_source": "", "personalization_status": ""}

    text, sources = gather_text(website)

    if debug:
        print("    [отладка] страниц собрано: {}".format(len(sources)))
        for s in sources:
            print("    [отладка]   {}".format(s))
        print("    [отладка] символов текста: {}".format(len(text)))
        print("    [отладка] начало текста: {!r}".format(text[:400]))

    if len(text) < 300:
        result["personalization_status"] = "сайт не открылся или текста слишком мало"
        return result

    prompt = PROMPT.format(company=company, text=text, no_data=NO_DATA)

    try:
        answer = call_model(prompt)
        if debug:
            print("    [отладка] ответ модели: {!r}".format(answer))
    except subprocess.TimeoutExpired:
        result["personalization_status"] = "модель не ответила за отведённое время"
        return result
    except Exception as error:
        result["personalization_status"] = "ошибка запроса: {}".format(type(error).__name__)
        return result

    # Ответ короче 25 символов почти наверняка означает отказ или мусор.
    if NO_DATA in answer.upper() or len(answer) < 25:
        result["personalization_status"] = "фактов на сайте не нашлось"
        return result

    # Иногда модель начинает рассуждать о самом задании вместо ответа.
    # Такой текст в письмо попасть не должен ни при каких условиях.
    meta_markers = ("в задаче", "в базе", "seed.csv", "несостыков", "нестороннее",
                    "прежде чем писать", "мой ответ", "я не могу", "уточните")
    if any(marker in answer.lower() for marker in meta_markers):
        result["personalization_status"] = "модель ушла в рассуждение, нужна ручная проверка"
        result["personalization"] = answer
        result["personalization_source"] = " | ".join(sources)
        return result

    result["personalization"] = answer
    result["personalization_source"] = " | ".join(sources)
    result["personalization_status"] = "ок"
    return result


def main():
    parser = argparse.ArgumentParser(description="Персонализация по тексту сайта")
    parser.add_argument("--input", default="data/checked.csv")
    parser.add_argument("--output", default="data/final.csv")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--backend", choices=["cli", "api"], default="cli",
                        help="cli работает на подписке, api требует ключ")
    parser.add_argument("--debug", action="store_true",
                        help="показать, какой текст ушёл в модель и что она вернула")
    args = parser.parse_args()

    model = os.getenv("MODEL", "claude-haiku-4-5-20251001")
    call_model = make_cli_caller() if args.backend == "cli" else make_api_caller(model)
    print("Режим: {}\n".format(args.backend))

    rows = read_csv(args.input)
    if args.limit:
        rows = rows[: args.limit]

    for i, row in enumerate(rows, 1):
        company = (row.get("company") or "").strip()
        website = (row.get("website") or "").strip()
        print("[{}/{}] {}".format(i, len(rows), company))
        row.update(personalize_one(call_model, company, website, debug=args.debug))
        print("    {}: {}".format(row["personalization_status"], row["personalization"][:90]))

    write_csv(args.output, rows)

    ok = sum(1 for r in rows if r.get("personalization_status") == "ок")
    print("\nПерсонализация получена: {} из {}".format(ok, len(rows)))
    print("Без персонализации: {}. Это не ошибка, а отсутствие фактов на сайте.".format(len(rows) - ok))


if __name__ == "__main__":
    main()
