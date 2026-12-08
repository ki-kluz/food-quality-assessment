# Локальный запуск текстовой оценки

В интегрированной рабочей копии FoodQA с Python 3.11 выполните команды из корня репозитория.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
export PYTHONPATH=backend/src
```

## Справочник в PostgreSQL

Для первого запуска используйте работающий локальный PostgreSQL и новую демонстрационную БД. Команды ниже предполагают доступ текущего пользователя через локальный сокет. Если сервер использует другой сокет, порт или пользователя, задайте параметры в URL и укажите их при создании базы.

```sh
createdb foodqa_demo
export FOODQA_DATABASE_URL=postgresql:///foodqa_demo
psql -X -v ON_ERROR_STOP=1 -1 -d "$FOODQA_DATABASE_URL" -f database/migrations/001_ingredient_catalog.sql
python -m foodqa.infrastructure.seed
```

Миграция применяется один раз к новой базе. Загрузчик читает три обезличенных тестовых эталона и их веса из `docs/fixtures/text-assessment.json`. Повторный запуск сохраняет идентичные записи. Конфликт существующих значений прерывает транзакцию. Поиск использует точное совпадение нормализованной строки.

## Сервер и форма

```sh
python -m uvicorn foodqa.main:app --host 127.0.0.1 --port 8000
```

Откройте в браузере [локальную форму](http://127.0.0.1:8000/). Для примера «эталон а, эталон б» ожидайте 87/100 и штрафы 8 и 5. Страница и API используют один адрес. Если переменная `FOODQA_DATABASE_URL` отсутствует при старте, приложение загружает те же демонстрационные записи в память.

Стенд рассчитан на локальный анонимный ввод без истории. Для запуска из Telegram необходимы HTTPS, кнопка бота и проверка подписи и срока действия initData на сервере.

## Проверки

```sh
export FOODQA_TEST_DATABASE_URL="$FOODQA_DATABASE_URL"
python -m pytest backend/tests
```

Серверные тесты с PostgreSQL ожидают уже заполненную демонстрационную БД. Если переменная `FOODQA_TEST_DATABASE_URL` отсутствует, pytest отмечает эти проверки как пропущенные.
