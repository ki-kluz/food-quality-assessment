#!/bin/bash
cd "$(dirname "$0")/.." || exit 1
while true; do
  printf '\nFoodQA · Тесты текущей ветки\n'
  printf '1  Модульные проверки\n2  API и PostgreSQL\n3  Проверка формулы по SD\n4  Распознавание этикетки\n5  Ручной стенд\n6  Интерфейс в Chromium\n7  OCR, нагрузка и восстановление БД\n8  Весь набор и отчёт о покрытии\n9  Архив до PR 13 (отдельно)\n0  Выход\n'
  read -r -p "Номер режима и Enter  " number || exit 0
  case "$number" in
    1) args=(unit -v) ;;
    2) args=(api) ;;
    3) args=(formula) ;;
    4) args=(ocr) ;;
    5) args=(manual) ;;
    6) args=(ui) ;;
    7) args=(system) ;;
    8) args=(all --coverage) ;;
    9) args=(legacy) ;;
    0) exit 0 ;;
    *) continue ;;
  esac
  python3 tests/run.py "${args[@]}"
  read -r -p "Нажмите Enter для возврата в меню " pause || exit 0
done
