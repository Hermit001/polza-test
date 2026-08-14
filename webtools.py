"""
Общие утилиты для всех скриптов: загрузка страниц с кэшем, работа с CSV.

Вынесено отдельно, чтобы логика скачивания была в одном месте:
если понадобится поменять таймаут или добавить прокси, правка делается здесь,
а не в трёх файлах.
"""

import csv
import hashlib
import time
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

CACHE_DIR = Path("cache")
TIMEOUT = 15          # секунд на запрос
PAUSE = 1.0           # пауза между обращениями к разным сайтам
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/122.0 Safari/537.36"
)


def normalize_url(url: str) -> str:
    """Приводит адрес к виду со схемой. 'example.com' -> 'https://example.com'."""
    url = (url or "").strip()
    if not url:
        return ""
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    return url.rstrip("/")


def domain_of(url_or_email: str) -> str:
    """Достаёт домен из адреса сайта или из email."""
    value = (url_or_email or "").strip().lower()
    if "@" in value:
        return value.split("@")[-1]
    return urlparse(normalize_url(value)).netloc.replace("www.", "")


def _cache_path(url: str) -> Path:
    """Имя файла кэша это хэш адреса, чтобы не упираться в длину имени."""
    return CACHE_DIR / (hashlib.sha256(url.encode()).hexdigest()[:20] + ".html")


def fetch(url: str, use_cache: bool = True) -> str:
    """
    Скачивает страницу и возвращает HTML. При ошибке возвращает пустую строку,
    чтобы вызывающий код мог просто проверить результат и идти дальше.
    """
    url = normalize_url(url)
    if not url:
        return ""

    path = _cache_path(url)
    if use_cache and path.exists():
        return path.read_text(encoding="utf-8", errors="ignore")

    try:
        response = requests.get(
            url,
            timeout=TIMEOUT,
            headers={"User-Agent": USER_AGENT, "Accept-Language": "ru,en;q=0.8"},
            allow_redirects=True,
        )
        # Кодировку часто отдают неправильно, поэтому доверяем определению по содержимому.
        response.encoding = response.apparent_encoding or response.encoding
        html = response.text if response.status_code == 200 else ""
    except requests.RequestException:
        html = ""

    if html:
        CACHE_DIR.mkdir(exist_ok=True)
        path.write_text(html, encoding="utf-8")
    time.sleep(PAUSE)
    return html


def content_text(html: str, limit: int = 6000) -> str:
    """
    Достаёт из HTML именно содержание, отбрасывая навигацию.

    Приём простой и работает почти везде: пункт меню это короткая строка
    из одного-двух слов, а факт о компании это длинная строка или строка
    с цифрой. На сайтах с большим каталогом меню занимает несколько тысяч
    символов и без такой фильтрации вытесняет из выборки весь полезный текст.
    """
    if not html:
        return ""
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "svg", "nav", "footer", "form"]):
        tag.decompose()

    lines = []
    seen = set()
    for line in soup.get_text("\n", strip=True).split("\n"):
        line = line.strip()
        if not line or line in seen:
            continue
        has_digit = any(ch.isdigit() for ch in line)
        # Длинная строка это почти наверняка предложение.
        # Короткая с цифрой это факт вроде «более 1700 станков с 2007 года».
        if len(line) > 45 or (len(line) > 20 and has_digit):
            lines.append(line)
            seen.add(line)

    return "\n".join(lines)[:limit]


def visible_text(html: str, limit: int = 6000) -> str:
    """
    Достаёт из HTML читаемый текст: выкидывает скрипты, стили и навигацию,
    схлопывает пустые строки. limit ограничивает размер, чтобы не гнать
    в модель мегабайт разметки.
    """
    if not html:
        return ""
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "svg", "nav", "footer", "form"]):
        tag.decompose()
    text = soup.get_text("\n", strip=True)
    lines = [line for line in text.split("\n") if len(line) > 2]
    return "\n".join(lines)[:limit]


def find_links(html: str, base_url: str, keywords: list) -> list:
    """Возвращает ссылки со страницы, в адресе которых есть одно из ключевых слов."""
    if not html:
        return []
    soup = BeautifulSoup(html, "html.parser")
    found = []
    for a in soup.find_all("a", href=True):
        href = a["href"].lower()
        if any(word in href for word in keywords):
            found.append(urljoin(normalize_url(base_url) + "/", a["href"]))
    # dict.fromkeys убирает дубли, сохраняя порядок.
    # Срез ограничивает обход, чтобы не ходить по сайту бесконечно:
    # десяти ссылок хватает, чтобы поймать нестандартно названный раздел контактов.
    return list(dict.fromkeys(found))[:10]


def read_csv(path: str) -> list:
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def write_csv(path: str, rows: list, fieldnames: list = None) -> None:
    if not rows:
        print(f"Нечего записывать в {path}")
        return
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    fieldnames = fieldnames or list(rows[0].keys())
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    print(f"Записано строк: {len(rows)} → {path}")
