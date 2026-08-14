"""Собирает итоговую таблицу для сдачи из рабочих CSV."""
import csv, re
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

INK, ACC, GREY = "1B2430", "1F5F8B", "5B6875"
thin = Side(style="thin", color="D5DDE5")

def read(path):
    return list(csv.DictReader(open(path, encoding="utf-8-sig")))

def head(ws, row, values, height=34):
    for i, v in enumerate(values, 1):
        c = ws.cell(row=row, column=i, value=v)
        c.font = Font(name="Calibri", sz=9.5, bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor=ACC)
        c.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")
    ws.row_dimensions[row].height = height

def title(ws, text, sub=""):
    ws["A1"] = text
    ws["A1"].font = Font(name="Calibri", sz=14, bold=True, color=INK)
    if sub:
        ws["A2"] = sub
        ws["A2"].font = Font(name="Calibri", sz=9, italic=True, color=GREY)

wb = Workbook()

# ---------------- Лист 1: База ----------------
ws = wb.active; ws.title = "База"
title(ws, "База для аутрича Polza Agency",
      "60 российских B2B-компаний. Колонка «Проверки» показывает, что подтверждено, а что требует взгляда человека.")
cols = ["#", "Компания", "Сайт", "Имя контакта", "Должность", "Email", "Тип адреса",
        "Домен принимает почту", "Домен совпал с сайтом", "Персонализация",
        "Источник персонализации", "Сегмент", "Заметки"]
head(ws, 4, cols)

rows = read("data/final.csv")
for i, r in enumerate(rows, 1):
    rr = 4 + i
    values = [i, r.get("company",""), r.get("website",""), r.get("contact_name",""),
              r.get("contact_position",""), r.get("email",""), r.get("email_type",""),
              r.get("mx_ok",""), r.get("domain_match",""), r.get("personalization",""),
              r.get("personalization_source",""), r.get("segment",""), r.get("notes","")]
    for c, v in enumerate(values, 1):
        cell = ws.cell(row=rr, column=c, value=v)
        cell.font = Font(name="Calibri", sz=10, color=INK)
        cell.alignment = Alignment(wrap_text=(c in (10, 11, 13)), vertical="top")
        cell.border = Border(bottom=thin)
    if not r.get("email"):
        for c in range(1, len(cols)+1):
            ws.cell(row=rr, column=c).fill = PatternFill("solid", fgColor="FBEDEA")
    ws.row_dimensions[rr].height = 46

for col, w in zip("ABCDEFGHIJKLM", [4, 32, 26, 22, 20, 28, 11, 12, 12, 62, 34, 22, 30]):
    ws.column_dimensions[col].width = w
ws.freeze_panes = "B5"

# ---------------- Лист 2: Письма ----------------
w2 = wb.create_sheet("Письма")
title(w2, "Цепочка из трёх писем",
      "Количество слов посчитано скриптом по телу письма, без темы и подписи. Лимит 120.")
head(w2, 4, ["Письмо", "Когда", "Тема", "Тело", "Слов"], 24)

text = open("pisma.md", encoding="utf-8").read()
bodies = re.findall(r"\*\*Тело:\*\*(.*?)\*Слов в теле: (\d+)\*", text, re.S)
subjects = re.findall(r"\*\*Тема:\*\* (.+)", text)
when = ["первое касание", "через 3 дня", "через 5 дней"]
for i, ((body, words), subject) in enumerate(zip(bodies, subjects), 1):
    rr = 4 + i
    for c, v in enumerate([i, when[i-1], subject.strip(), body.strip(), int(words)], 1):
        cell = w2.cell(row=rr, column=c, value=v)
        cell.font = Font(name="Calibri", sz=10, color=INK)
        cell.alignment = Alignment(wrap_text=(c == 4), vertical="top")
        cell.border = Border(bottom=thin)
    w2.row_dimensions[rr].height = 200
for col, w in zip("ABCDE", [8, 16, 24, 95, 8]):
    w2.column_dimensions[col].width = w

# ---------------- Лист 3: Задача 4 ----------------
w3 = wb.create_sheet("Задача 4")
title(w3, "Разбор вашей таблицы на 15 компаний",
      "Скриптом вслепую не прогонялась. Шесть строк с подтверждённым браком, каждая проверена открытием сайта.")
src = read("data/polza_15_proverka.csv")
head(w3, 4, ["#", "Компания в таблице", "Email в таблице", "Сайт в таблице", "Вердикт",
             "Что не так", "Кому на самом деле принадлежит сайт", "Исправленный сайт", "Проверял лично"])
for i, r in enumerate(src, 1):
    rr = 4 + i
    values = [r["n"], r["company_in_table"], r["email_in_table"], r["website_in_table"],
              r["verdict"], r["what_is_wrong"], r["who_actually_owns_site"],
              r["corrected_website"], r["checked"]]
    for c, v in enumerate(values, 1):
        cell = w3.cell(row=rr, column=c, value=v)
        cell.font = Font(name="Calibri", sz=10, color=INK)
        cell.alignment = Alignment(wrap_text=(c in (6, 7)), vertical="top")
        cell.border = Border(bottom=thin)
    if r["verdict"] == "брак":
        for c in range(1, 10):
            w3.cell(row=rr, column=c).fill = PatternFill("solid", fgColor="FBEDEA")
    w3.row_dimensions[rr].height = 54
for col, w in zip("ABCDEFGHI", [4, 24, 28, 24, 20, 56, 44, 22, 14]):
    w3.column_dimensions[col].width = w

wb.save("Polza_testovoe_Nikita.xlsx")
print("собрано: строк базы {}, писем {}, строк задачи 4 {}".format(len(rows), len(bodies), len(src)))
