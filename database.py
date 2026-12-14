import csv
import pg8000
from datetime import datetime

# --- ПОДКЛЮЧЕНИЕ И ИНИЦИАЛИЗАЦИЯ ---

def get_connection():
    """Создает новое подключение к PostgreSQL."""
    conn = pg8000.connect(
        database="planner",
        user="postgres",
        password="123",
        host="127.0.0.1",
        port=5432
    )
    conn.autocommit = True
    return conn

def init_db():
    """Синхронизирует счетчики автоинкремента (SEQUENCE) после ручного импорта ID."""
    conn = get_connection()
    try:
        with conn:
            with conn.cursor() as cursor:
                tables = ["resource", "process", "operation", '"order"', "schedule_item"]
                for tbl in tables:
                    cursor.execute(
                        f"SELECT setval(pg_get_serial_sequence('{tbl}', 'id'), COALESCE((SELECT MAX(id) FROM {tbl}), 0) + 1, false);"
                    )
        print("Счетчики ID в PostgreSQL успешно синхронизированы.")
    except Exception as e:
        print("Примечание при проверке счетчиков:", e)


# --- ОБЩИЕ МЕТОДЫ УДАЛЕНИЯ И ИЗМЕНЕНИЯ (PATCH) ---

def delete_record(table_name: str, record_id: int):
    """Удаление записи по ID с очисткой зависимых записей расписания."""
    conn = get_connection()
    try:
        with conn:
            with conn.cursor() as cursor:
                if table_name == "resource":
                    cursor.execute("DELETE FROM schedule_item WHERE employee_id = %s OR machine_id = %s;", (record_id, record_id))
                elif table_name == "order":
                    cursor.execute("DELETE FROM schedule_item WHERE order_id = %s;", (record_id,))
                
                quoted_table = f'"{table_name}"' if table_name == "order" else table_name
                cursor.execute(f"DELETE FROM {quoted_table} WHERE id = %s;", (record_id,))
    finally:
        pass

def clear_table(table_name: str):
    """Удаляет ВСЕ сущности (очищает таблицу) с каскадным удалением зависимостей."""
    allowed_tables = ["resource", "process", "operation", "order", "schedule_item"]
    if table_name not in allowed_tables:
        raise ValueError("Недопустимое имя таблицы")
        
    conn = get_connection()
    try:
        with conn:
            with conn.cursor() as cursor:
                quoted_table = f'"{table_name}"' if table_name == "order" else table_name
                cursor.execute(f"TRUNCATE TABLE {quoted_table} CASCADE;")
    finally:
        pass

def patch_record(table_name: str, record_id: int, updates: dict):
    """Частичное обновление (Патч) полей любой сущности по ID."""
    allowed_tables = ["resource", "process", "operation", "order", "schedule_item"]
    if table_name not in allowed_tables:
        raise ValueError("Недопустимое имя таблицы")
    if not updates:
        return

    quoted_table = f'"{table_name}"' if table_name == "order" else table_name
    
    set_clauses = []
    values = []
    for field, value in updates.items():
        set_clauses.append(f"{field} = %s")
        values.append(value)
    
    values.append(record_id)
    sql = f"UPDATE {quoted_table} SET {', '.join(set_clauses)} WHERE id = %s;"
    
    conn = get_connection()
    try:
        with conn:
            with conn.cursor() as cursor:
                cursor.execute(sql, tuple(values))
    finally:
        pass

# --- РАБОТА С СУЩНОСТЬЮ: РЕСУРСЫ (RESOURCE) ---

def add_resource(name: str, r_type: str, r_id: int = None):
    """Одиночное сохранение ресурса."""
    conn = get_connection()
    try:
        with conn:
            with conn.cursor() as cursor:
                if r_id is not None:
                    cursor.execute("INSERT INTO resource (id, name, type) VALUES (%s, %s, %s);", (r_id, name, r_type))
                else:
                    cursor.execute("INSERT INTO resource (name, type) VALUES (%s, %s);", (name, r_type))
    finally:
        pass

def add_resources_batch(resources_list: list):
    """Множественное сохранение ресурсов (Список кортежей: (id, name, type))."""
    conn = get_connection()
    try:
        with conn:
            with conn.cursor() as cursor:
                cursor.executemany("INSERT INTO resource (id, name, type) VALUES (%s, %s, %s);", resources_list)
    finally:
        pass

def get_resource_by_id(r_id: int):
    """Получение одного ресурса по ID."""
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT id, name, type FROM resource WHERE id = %s;", (r_id,))
            return cursor.fetchone()
    finally:
        pass

# --- РАБОТА С СУЩНОСТЬЮ: ЗАКАЗЫ (ORDER) ---

def add_order(process_id: int, quantity: int, date_start: datetime, deadline: datetime, fine: float, weight: float, o_id: int = None):
    """Одиночное сохранение заказа."""
    conn = get_connection()
    try:
        with conn:
            with conn.cursor() as cursor:
                if o_id is not None:
                    cursor.execute('INSERT INTO "order" (id, process_id, quantity, date_start, deadline, fine, weight) VALUES (%s, %s, %s, %s, %s, %s, %s);', 
                                   (o_id, process_id, quantity, date_start, deadline, fine, weight))
                else:
                    cursor.execute('INSERT INTO "order" (process_id, quantity, date_start, deadline, fine, weight) VALUES (%s, %s, %s, %s, %s, %s);', 
                                   (process_id, quantity, date_start, deadline, fine, weight))
    finally:
        pass

def get_order_by_id(o_id: int):
    """Получение одного заказа по ID."""
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute('SELECT id, date_start, deadline, fine, weight, process_id FROM "order" WHERE id = %s;', (o_id,))
            return cursor.fetchone()
    finally:
        pass

# --- СБОРКА И ПАКЕТНОЕ СОХРАНЕНИЕ ДАННЫХ ДЛЯ АЛГОРИТМА ---

def load_data_from_db():
    """Сборка всей структуры данных из БД для алгоритма планирования в python_try.py."""
    from python_try import Resource as DBResource, Order as DBOrder, Operation as DBOp, TechnicalProcess as DBTP
    
    conn = get_connection()
    try:
        cursor = conn.cursor()
        
        cursor.execute("SELECT id, name, type FROM resource;")
        machines, workers = [], []
        for r_id, name, r_type in cursor.fetchall():
            if r_type in ['machine', 'Станок']: 
                machines.append(DBResource(r_id, name, is_machine=True))
            else: 
                workers.append(DBResource(r_id, name, is_machine=False))
                
        cursor.execute("SELECT id, process_id, name, duration FROM operation ORDER BY sequence_number;")
        all_ops, all_tps = {}, {}
        for op_id, proc_id, op_name, duration in cursor.fetchall():
            all_ops[op_id] = DBOp(op_id, op_name, duration)
            if proc_id not in all_tps: 
                all_tps[proc_id] = DBTP(proc_id, [])
            all_tps[proc_id].operation_ids.append(op_id)
            
        cursor.execute('SELECT id, date_start, deadline, fine, weight, process_id FROM public."order";')
        orders = []
        for o_id, start_dt, deadline_dt, fine, weight, proc_id in cursor.fetchall():
            s_dt = start_dt if isinstance(start_dt, datetime) else datetime.strptime(str(start_dt)[:16], '%Y-%m-%d %H:%M')
            d_dt = deadline_dt if isinstance(deadline_dt, datetime) else datetime.strptime(str(deadline_dt)[:16], '%Y-%m-%d %H:%M')
            orders.append(DBOrder(o_id, s_dt, d_dt, fine, weight, proc_id))
        return machines, workers, all_ops, all_tps, orders

    finally:
        pass

def save_schedule_transaction(schedule_items_list):
    """Сохранение элементов расписания пакетом в рамках одной транзакции."""
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("TRUNCATE schedule_item CASCADE;")
            
            batch_data = [
                (item['order_id'], item['operation_id'], item['employee_id'], item['machine_id'], item['start_time'], item['end_time'])
                for item in schedule_items_list
            ]
            
            cursor.executemany(
                "INSERT INTO schedule_item (order_id, operation_id, employee_id, machine_id, start_time, end_time) VALUES (%s, %s, %s, %s, %s, %s);", 
                batch_data
            )
        conn.commit()
        print("Успешно! Расписание обновлено в базе данных.")
    except Exception as e:
        print("Ошибка транзакции при сохранении расписания:", e)
    finally:
        pass


def load_csv_data():
    """Первичное наполнение БД из CSV файлов с автоматическим определением разделителя и защитой кодировок."""
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) FROM resource;")
            if cursor.fetchone()[0] > 0:
                return  # Если данные уже есть, повторно не заполняем
                
        print("Начало чтения CSV файлов...")

        # 1. Наполнение ресурсов (errors='ignore' для обхода ошибок кодировок)
        try:
            with open('csv/resources.csv', mode='r', encoding='utf-8-sig', errors='ignore') as f:
                content = f.read()
                # Автоматически определяем, какой разделитель использовал Excel: ; или ,
                delim = ';' if ';' in content else ','
                f.seek(0)
                
                with conn.cursor() as cursor:
                    for row in csv.DictReader(f, delimiter=delim):
                        cursor.execute("INSERT INTO resource (id, name, type) VALUES (%s, %s, %s);", 
                                       (int(row['id']), row['name'], row['type']))
            print("-> resources.csv успешно загружен.")
        except Exception as e: 
            print(f"Пропуск resources.csv: {e}")
        
        # 2. Наполнение техпроцессов (products.csv)
        try:
            with open('csv/products.csv', mode='r', encoding='utf-8', errors='ignore') as f:
                content = f.read()
                delim = ';' if ';' in content else ','
                f.seek(0)
                
                with conn.cursor() as cursor:
                    for row in csv.DictReader(f, delimiter=delim):
                        cursor.execute("INSERT INTO process (id, name) VALUES (%s, %s);", 
                                       (int(row['id']), row['name']))
            print("-> products.csv успешно загружен.")
        except Exception as e: 
            print(f"Пропуск products.csv: {e}")
        
        # 3. Наполнение операций
        try:
            with open('csv/operations.csv', mode='r', encoding='utf-8', errors='ignore') as f:
                content = f.read()
                delim = ';' if ';' in content else ','
                f.seek(0)
                
                with conn.cursor() as cursor:
                    for row in csv.DictReader(f, delimiter=delim):
                        cursor.execute(
                            "INSERT INTO operation (id, process_id, name, sequence_number, duration) VALUES (%s, %s, %s, %s, %s);", 
                            (int(row['id']), int(row['process_id']), row['name'], int(row['sequence_number']), int(row['duration']))
                        )
            print("-> operations.csv успешно загружен.")
        except Exception as e: 
            print(f"Пропуск operations.csv: {e}")
        
        # 4. Наполнение заказов
        try:
            with open('csv/orders.csv', mode='r', encoding='utf-8', errors='ignore') as f:
                content = f.read()
                delim = ';' if ';' in content else ','
                f.seek(0)
                
                with conn.cursor() as cursor:
                    for row in csv.DictReader(f, delimiter=delim):
                        d_start = datetime.strptime(row['date_start'], '%Y-%m-%d %H:%M')
                        d_dead = datetime.strptime(row['deadline'], '%Y-%m-%d %H:%M')
                        cursor.execute(
                            'INSERT INTO "order" (id, process_id, quantity, date_start, deadline, fine, weight) VALUES (%s, %s, %s, %s, %s, %s, %s);',
                            (int(row['id']), int(row['process_id']), int(row['quantity']), d_start, d_dead, float(row['fine']), float(row['weight']))
                        )
            print("-> orders.csv успешно загружен.")
        except Exception as e: 
            print(f"Пропуск orders.csv: {e}")
        
        conn.commit()
        print("База данных успешно наполнена из CSV файлов!")
    finally:
        pass

# --- НОВЫЕ МЕТОДЫ ДЛЯ ВЕБ-ИНТЕРФЕЙСА (ЗАДАНИЕ №4) ---

def get_all_products():
    """Возвращает список всех изделий/техпроцессов для выпадающего списка."""
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT id, name FROM process ORDER BY id;")
            return [{"id": r[0], "name": r[1]} for r in cursor.fetchall()]
    finally:
        pass

def get_all_processes_with_ops():
    """Возвращает техпроцессы вместе со списком их операций."""
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT id, name FROM process ORDER BY id;")
            processes = {r[0]: {"id": r[0], "name": r[1], "operations": []} for r in cursor.fetchall()}
            
            cursor.execute("SELECT id, process_id, name, sequence_number, duration FROM operation ORDER BY process_id, sequence_number;")
            for op_id, proc_id, op_name, seq, dur in cursor.fetchall():
                if proc_id in processes:
                    processes[proc_id]["operations"].append({
                        "id": op_id,
                        "name": op_name,
                        "sequence_number": seq,
                        "duration": dur
                    })
            return list(processes.values())
    finally:
        pass

def add_process_with_operations(name: str, operations: list):
    """Создает новое изделие (техпроцесс) и привязывает к нему список операций."""
    conn = get_connection()
    with conn:
        with conn.cursor() as cursor:
            cursor.execute("INSERT INTO process (name) VALUES (%s) RETURNING id;", (name,))
            row = cursor.fetchone()
            proc_id = int(list(row).pop(0))
            for idx, op in enumerate(operations, start=1):
                cursor.execute(
                    "INSERT INTO operation (process_id, name, sequence_number, duration) VALUES (%s, %s, %s, %s);",
                    (proc_id, op["name"], idx, int(op["duration"]))
                )
            return proc_id



def get_sorted_schedule(sort_by: str = "start_time", order: str = "asc"):
    """Возвращает расписание с названиями сущностей, серверной сортировкой и флагом просрочки."""
    allowed_columns = {
        "order_id": "s.order_id",
        "operation_name": "op.name",
        "employee_name": "emp.name",
        "machine_name": "mach.name",
        "start_time": "s.start_time",
        "end_time": "s.end_time"
    }
    col = allowed_columns.get(sort_by, "s.start_time")
    direction = "DESC" if str(order).lower() == "desc" else "ASC"

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            sql = f"""
                SELECT 
                    s.order_id,
                    op.name AS operation_name,
                    emp.name AS employee_name,
                    mach.name AS machine_name,
                    s.start_time,
                    s.end_time,
                    o.deadline
                FROM schedule_item s
                JOIN operation op ON s.operation_id = op.id
                JOIN resource emp ON s.employee_id = emp.id
                JOIN resource mach ON s.machine_id = mach.id
                JOIN "order" o ON s.order_id = o.id
                ORDER BY {col} {direction};
            """
            cursor.execute(sql)
            rows = cursor.fetchall()
            
            # Определяем, какие заказы просрочены (по самой поздней операции заказа)
            order_max_end = {}
            order_deadline = {}
            for r in rows:
                oid, _, _, _, _, end_t, dead_t = r
                order_deadline[oid] = dead_t
                if oid not in order_max_end or end_t > order_max_end[oid]:
                    order_max_end[oid] = end_t

            result = []
            for r in rows:
                oid, op_name, emp_name, mach_name, start_t, end_t, dead_t = r
                is_overdue = order_max_end[oid] > order_deadline[oid]
                result.append({
                    "order_id": oid,
                    "operation_name": op_name,
                    "employee_name": emp_name,
                    "machine_name": mach_name,
                    "start_time": start_t.strftime('%Y-%m-%d %H:%M') if isinstance(start_t, datetime) else str(start_t),
                    "end_time": end_t.strftime('%Y-%m-%d %H:%M') if isinstance(end_t, datetime) else str(end_t),
                    "is_overdue": is_overdue
                })
            return result
    finally:
        pass

def get_timeline_and_stats():
    """Возвращает данные для vis.js Timeline и полную статистику с загрузкой ресурсов."""
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            # 1. Получаем все ресурсы (группы для шкалы)
            cursor.execute("SELECT id, name, type FROM resource ORDER BY type DESC, id;")
            resources = cursor.fetchall()
            groups = []
            res_busy_hours = {}
            for r_id, r_name, r_type in resources:
                label = f"{'Станок' if r_type in ['machine', 'Станок'] else 'Сотрудник'}: {r_name}"
                groups.append({"id": r_id, "content": label})
                res_busy_hours[r_id] = 0.0

            # 2. Получаем элементы расписания с деталями
            sql = """
                SELECT 
                    s.id,
                    s.order_id,
                    op.name AS operation_name,
                    s.employee_id,
                    emp.name AS employee_name,
                    s.machine_id,
                    mach.name AS machine_name,
                    s.start_time,
                    s.end_time,
                    o.deadline,
                    o.weight
                FROM schedule_item s
                JOIN operation op ON s.operation_id = op.id
                JOIN resource emp ON s.employee_id = emp.id
                JOIN resource mach ON s.machine_id = mach.id
                JOIN "order" o ON s.order_id = o.id
                ORDER BY s.start_time;
            """
            cursor.execute(sql)
            rows = cursor.fetchall()

            if not rows:
                return {
                    "groups": groups,
                    "items": [],
                    "stats": {
                        "total_fine": 0,
                        "delayed_count": 0,
                        "last_end": "-",
                        "utilization": []
                    }
                }

            # 3. Считаем просрочки, штрафы и общий горизонт планирования
            order_max_end = {}
            order_deadline = {}
            order_weight = {}
            min_start = None
            max_end = None

            for r in rows:
                _, oid, _, _, _, _, _, start_t, end_t, dead_t, weight = r
                order_deadline[oid] = dead_t
                order_weight[oid] = weight
                if oid not in order_max_end or end_t > order_max_end[oid]:
                    order_max_end[oid] = end_t
                if min_start is None or start_t < min_start:
                    min_start = start_t
                if max_end is None or end_t > max_end:
                    max_end = end_t

            total_fine = 0.0
            delayed_count = 0
            overdue_orders = set()

            for oid, end_t in order_max_end.items():
                if end_t > order_deadline[oid]:
                    delay_hours = int((end_t - order_deadline[oid]).total_seconds() // 3600)
                    if delay_hours > 0:
                        overdue_orders.add(oid)
                        delayed_count += 1
                        total_fine += delay_hours * order_weight[oid]

            # 4. Формируем элементы временной шкалы (отдельно для станка и сотрудника) и считаем часы работы
            items = []
            for r in rows:
                s_id, oid, op_name, emp_id, emp_name, mach_id, mach_name, start_t, end_t, _, _ = r
                dur_hours = (end_t - start_t).total_seconds() / 3600.0
                if emp_id in res_busy_hours:
                    res_busy_hours[emp_id] += dur_hours
                if mach_id in res_busy_hours:
                    res_busy_hours[mach_id] += dur_hours

                is_overdue = oid in overdue_orders
                start_str = start_t.strftime('%Y-%m-%d %H:%M')
                end_str = end_t.strftime('%Y-%m-%d %H:%M')
                
                tooltip = (
                    f"Заказ #{oid} | Операция: {op_name}\n"
                    f"Сотрудник: {emp_name} | Станок: {mach_name}\n"
                    f"Время: {start_str} — {end_str}"
                )
                item_class = "vis-item-overdue" if is_overdue else "vis-item-normal"
                content_label = f"Заказ #{oid}: {op_name}"

                # Элемент на строке сотрудника
                items.append({
                    "id": f"emp_{s_id}",
                    "group": emp_id,
                    "content": content_label,
                    "start": start_t.isoformat(),
                    "end": end_t.isoformat(),
                    "title": tooltip,
                    "className": item_class
                })
                # Элемент на строке станка
                items.append({
                    "id": f"mach_{s_id}",
                    "group": mach_id,
                    "content": content_label,
                    "start": start_t.isoformat(),
                    "end": end_t.isoformat(),
                    "title": tooltip,
                    "className": item_class
                })

            # 5. Загрузка каждого ресурса в процентах от общего времени расписания
            total_span_hours = max((max_end - min_start).total_seconds() / 3600.0, 1.0)
            utilization = []
            for g in groups:
                r_id = g["id"]
                pct = round((res_busy_hours.get(r_id, 0.0) / total_span_hours) * 100, 1)
                utilization.append({
                    "name": g["content"],
                    "percent": min(pct, 100.0)
                })

            return {
                "groups": groups,
                "items": items,
                "stats": {
                    "total_fine": round(total_fine, 2),
                    "delayed_count": delayed_count,
                    "last_end": max_end.strftime('%d.%m.%Y %H:%M'),
                    "utilization": utilization
                }
            }
    finally:
        pass
