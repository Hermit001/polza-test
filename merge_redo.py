"""
Возвращает переделанные строки в основной файл.

Зачем нужен. Полный прогон персонализации идёт около сорока минут, а поправить
после вычитки обычно нужно несколько строк. Гонять всю базу заново из-за четырёх
строк бессмысленно, поэтому они обрабатываются отдельным файлом и вклеиваются
обратно по адресу сайта.

Запуск:
    python merge_redo.py --base data/final.csv --redo data/redo_done.csv
"""

import argparse

from webtools import read_csv, write_csv

# Колонки, которые переносим из переделанного файла. Остальное в основном файле
# уже правильное, и трогать его не нужно.
FIELDS = ("company", "personalization", "personalization_source", "personalization_status")


def main():
    parser = argparse.ArgumentParser(description="Вклейка переделанных строк")
    parser.add_argument("--base", default="data/final.csv")
    parser.add_argument("--redo", default="data/redo_done.csv")
    args = parser.parse_args()

    base = read_csv(args.base)
    redo = {r["website"]: r for r in read_csv(args.redo)}

    merged, missed = 0, []
    for row in base:
        fresh = redo.get(row["website"])
        if not fresh:
            continue
        # Пустую персонализацию не подставляем: старая версия лучше, чем ничего.
        if not fresh.get("personalization"):
            missed.append(row["company"])
            continue
        for field in FIELDS:
            if field in fresh:
                row[field] = fresh[field]
        merged += 1
        print("обновлено: {}".format(row["company"]))

    write_csv(args.base, base)
    print("\nВклеено строк: {} из {}".format(merged, len(redo)))
    if missed:
        print("Не обновились, остались прежние версии: {}".format(", ".join(missed)))


if __name__ == "__main__":
    main()
