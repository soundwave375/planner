# Веб-система производственного планирования (Simulated Annealing)

Клиент-серверное веб-приложение для составления и оптимизации производственного расписания с использованием конструктивных правил приоритета (`FIFO`, `EDD`, `SPT`, `LPT`, `WSPT`) и метаэвристического **алгоритма имитации отжига (Simulated Annealing)**.

## Стек технологий
- **Backend:** Python 3, Flask, `pg8000`
- **База данных:** PostgreSQL
- **Frontend:** HTML5, Bootstrap 5, JavaScript (Fetch API), `vis.js Timeline`

## Установка и запуск
1. Установите зависимости:
   ```bash
   pip install flask pg8000
   ```
2. Создайте пустую базу данных `planner` в PostgreSQL (пользователь `postgres`, пароль в `database.py`, порт `5432`) и выполните скрипт структуры `sql/create_tables.sql` (либо запустите приложение — таблицы и данные инициализируются автоматически).
3. Исходные CSV-файлы для автозаполнения лежат в папке `csv/` (`resources.csv`, `products.csv`, `operations.csv`, `orders.csv`, а также тестовые наборы `orders_5.csv`, `orders_15.csv`, `orders_30.csv`).
4. Запустите локальный сервер:
   ```bash
   python app.py
   ```
5. Откройте в браузере адрес: `http://127.0.0.1:5000`
