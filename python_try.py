import os
import csv
import random
import math
import time
from datetime import datetime, timedelta
import database

# --- СТРУКТУРЫ ДАННЫХ (КЛАССЫ) ---

class Resource:
    def __init__(self, id_resource: int, name: str, is_machine: bool):
        self.id_resource = id_resource
        self.name = name
        self.is_machine = is_machine
        self.assigned_intervals = []

    def is_available(self, start_dt: datetime, end_dt: datetime) -> bool:
        for assigned_start, assigned_end in self.assigned_intervals:
            if start_dt < assigned_end and end_dt > assigned_start:
                return False
        return True


class Order:
    def __init__(self, id_order: int, date_start: datetime, deadline: datetime, fine: float, weight: float, tp_id: int):
        self.id_order = id_order
        self.date_start = date_start
        self.deadline = deadline
        self.fine = fine          # Почасовой штраф
        self.weight = weight      # Вес заказа (важность 1-5)
        self.tp_id = tp_id        # ID техпроцесса (в БД это process_id)


class Operation:
    def __init__(self, id_operation: int, name: str, duration: int):
        self.id_operation = id_operation
        self.name = name
        self.duration = duration  # Длительность в часах


class TechnicalProcess:
    def __init__(self, id_tp: int, operation_ids: list):
        self.id_tp = id_tp
        self.operation_ids = operation_ids


class ScheduleItem:
    def __init__(self, order_id: int, operation_id: int, employee_id: int, machine_id: int, start: datetime, end: datetime):
        self.order_id = order_id
        self.operation_id = operation_id
        self.employee_id = employee_id
        self.machine_id = machine_id
        self.start = start
        self.end = end

# --- ПРАВИЛА ПРИОРИТЕТА И ОЦЕНКА ---

def sort_orders(orders: list, rule: str, all_ops: dict, all_tps: dict) -> list:
    """Пункт 15: Сортировка заказов по 5 правилам приоритета."""
    def get_duration(o):
        tp = all_tps.get(o.tp_id)
        if not tp: return 0
        return sum(all_ops[op_id].duration for op_id in tp.operation_ids if op_id in all_ops)

    if rule == "FIFO":
        orders.sort(key=lambda o: o.id_order)
    elif rule == "EDD":
        orders.sort(key=lambda o: o.deadline)
    elif rule == "SPT":
        orders.sort(key=get_duration)
    elif rule == "LPT":
        orders.sort(key=get_duration, reverse=True)
    elif rule == "WSPT":
        orders.sort(key=lambda o: o.weight / get_duration(o) if get_duration(o) > 0 else 0, reverse=True)
        
    return orders


def evaluate_schedule(orders: list, schedule: list):
    """Пункт 17: Оценка критериев эффективности полученного расписания."""
    if not schedule:
        return 0, 0, 0, None
        
    total_weighted_fine = 0
    delayed_orders_count = 0
    max_delay = 0
    
    # Время окончания самой последней операции в системе
    last_operation_end = max(item.end for item in schedule)
    
    for ord in orders:
        order_items = [item for item in schedule if item.order_id == ord.id_order]
        if not order_items: 
            continue
            
        max_end = max(item.end for item in order_items)
        if max_end > ord.deadline:
            delay_hours = int((max_end - ord.deadline).total_seconds() // 3600)
            if delay_hours > 0:
                delayed_orders_count += 1
                # Расчет взвешенного штрафа
                total_weighted_fine += delay_hours * ord.weight
                if delay_hours > max_delay:
                    max_delay = delay_hours
                    
    return total_weighted_fine, delayed_orders_count, max_delay, last_operation_end

# --- АЛГОРИТМ ПЛАНИРОВАНИЯ ---

def build_schedule(orders: list, machines: list, workers: list, all_ops: dict, all_tps: dict, rule: str) -> list:
    """Строит расписание на основе выбранного правила приоритета."""
    # Очищаем интервалы занятости ресурсов перед расчетом
    for m in machines: m.assigned_intervals.clear()
    for w in workers: w.assigned_intervals.clear()

    # Применяем выбранное правило сортировки
    sorted_orders = sort_orders(orders, rule, all_ops, all_tps)

    result = []
    last_machine_idx = 0

    for ord in sorted_orders:
        tp = all_tps.get(ord.tp_id)
        if not tp: continue

        next_s = ord.date_start

        for op_id in tp.operation_ids:
            op = all_ops.get(op_id)
            if not op: continue

            placed = False
            for t_offset in range(1000): # Окно поиска в часах
                current_start = next_s + timedelta(hours=t_offset)
                current_end = current_start + timedelta(hours=op.duration)

                # Перебор станков (Round Robin)
                start_idx = last_machine_idx
                for i in range(len(machines)):
                    idx = (start_idx + i) % len(machines)
                    m = machines[idx]

                    # Перебираем доступных работников
                    for w in workers:
                        if m.is_available(current_start, current_end) and w.is_available(current_start, current_end):
                            # Создаем один элемент расписания
                            result.append(ScheduleItem(
                                order_id=ord.id_order,
                                operation_id=op.id_operation,
                                employee_id=w.id_resource,
                                machine_id=m.id_resource, # Станки опциональны, но используем
                                start=current_start,
                                end=current_end
                            ))
                            
                            # Занимаем интервалы ресурсов
                            m.assigned_intervals.append((current_start, current_end))
                            w.assigned_intervals.append((current_start, current_end))

                            next_s = current_end
                            placed = True
                            last_machine_idx = (idx + 1) % len(machines)
                            break
                    if placed: break
                if placed: break
                    
    return result

# --- алгоритм имитации отжига ---

def plan_simulated_annealing(
    orders,
    machines,
    workers,
    all_ops,
    all_tps,
    initial_temp: float = 1000.0,
    cooling_rate: float = 0.95,
    max_iterations: int = 500,
    max_time_sec: float = 10.0,
    rule: str = "FIFO"
):
    """
    Алгоритм Имитации отжига с настраиваемыми параметрами (без зашитых констант).
    Возвращает кортеж: (best_schedule, elapsed_time_sec).
    """
    start_perf_time = time.time()
    
    # Начальное решение строим по выбранному в интерфейсе правилу приоритета
    current_order_seq = sort_orders(list(orders), rule, all_ops, all_tps)
    current_schedule = build_schedule(current_order_seq, machines, workers, all_ops, all_tps, rule="NONE")
    current_fine, _, _, _ = evaluate_schedule(current_order_seq, current_schedule)
    
    best_order_seq = list(current_order_seq)
    best_schedule = current_schedule
    best_fine = current_fine
    
    T = float(initial_temp)
    alpha = float(cooling_rate)
    
    print(f"\n[ОТЖИГ] Старт ({rule}): T0={T}, alpha={alpha}, iter={max_iterations}, limit={max_time_sec}с. Штраф: {best_fine}")
    
    for iteration in range(int(max_iterations)):
        # Проверка лимита времени в секундах
        if time.time() - start_perf_time >= max_time_sec:
            print(f"[ОТЖИГ] Остановка по лимиту времени на итерации {iteration}.")
            break
            
        if T <= 1e-6:
            break
            
        # Генерируем соседнее решение: меняем местами 2 случайных заказа
        if len(current_order_seq) > 1:
            idx1, idx2 = random.sample(range(len(current_order_seq)), 2)
            new_order_seq = list(current_order_seq)
            new_order_seq[idx1], new_order_seq[idx2] = new_order_seq[idx2], new_order_seq[idx1]
        else:
            new_order_seq = list(current_order_seq)
            
        # Строим расписание строго в полученном порядке (rule="NONE", чтобы sort_orders не пересортировал обратно)
        new_schedule = build_schedule(new_order_seq, machines, workers, all_ops, all_tps, rule="NONE")
        new_fine, _, _, _ = evaluate_schedule(new_order_seq, new_schedule)
        
        delta = new_fine - current_fine
        
        # Критерий Метрополиса
        if delta < 0:
            current_order_seq = new_order_seq
            current_fine = new_fine
            if new_fine < best_fine:
                best_fine = new_fine
                best_schedule = new_schedule
                best_order_seq = new_order_seq
        else:
            probability = math.exp(-delta / T) if T > 0 else 0
            if random.random() < probability:
                current_order_seq = new_order_seq
                current_fine = new_fine
                
        # Охлаждаем температуру
        T *= alpha
        
    elapsed_time = round(time.time() - start_perf_time, 3)
    print(f"[ОТЖИГ] Завершено за {elapsed_time} с. Лучший штраф: {best_fine}")
    return best_schedule, elapsed_time


# --- ИНТЕРФЕЙС И МЕНЮ УПРАВЛЕНИЯ ---

def main():
    # Автоматически создаем таблицы в PostgreSQL, если их нет
    database.init_db()
    # Читаем CSV-файлы и наполняем пустую базу (без дублирования)
    database.load_csv_data()

    machines, workers, all_ops, all_tps, orders = [], [], {}, {}, []
    current_schedule = []
    active_rule = "FIFO"

    while True:
        print(f"\n=== ПЛАНИРОВЩИК ПРОИЗВОДСТВА (Текущее правило: {active_rule}) ===")
        print("1. Инициализировать БД из файла create_tables.sql")
        print("2. Загрузить исходные данные из БД для планирования")
        print("3. Сменить правило приоритета (FIFO, EDD, SPT, LPT, WSPT)")
        print("4. Рассчитать расписание для текущего правила и сохранить")
        print("5. НАЙТИ ГЛОБАЛЬНО ОПТИМАЛЬНОЕ РАСПИСАНИЕ (Перебор всех правил)")
        print("6. Вывести оценку эффективности текущего расписания")
        print("7. [Админ] Просмотр одной сущности по ID (Select)")
        print("8. [Админ] Частичное изменение данных (Patch)")
        print("9. [Админ] Удалить одну запись или очистить таблицу (Delete/Truncate)")
        print("0. Выход")
        
        choice = input("Выберите действие: ")
        
        if choice == "1":
            database.load_csv_data() 
            print("Выполнена попытка синхронизации данных.")

        elif choice == "2":
            try:
                machines, workers, all_ops, all_tps, orders = database.load_data_from_db()
                print(f"Данные успешно подтянуты из PostgreSQL! Заказов: {len(orders)}, Ресурсов: {len(machines) + len(workers)}")
            except Exception as e:
                print(f"Ошибка загрузки. Возможно база не создана: {e}")
                
        elif choice == "3":
            rule_input = input("Введите новое правило (FIFO/EDD/SPT/LPT/WSPT): ").upper()
            if rule_input in ["FIFO", "EDD", "SPT", "LPT", "WSPT"]:
                active_rule = rule_input
                print(f"Правило успешно изменено на {active_rule}!")
            else:
                print("Неверное имя правила.")
                
        elif choice == "4":
            if not orders:
                print("Ошибка: Сначала загрузите данные из базы (Пункт 2).")
            else:
                current_schedule = build_schedule(orders, machines, workers, all_ops, all_tps, active_rule)
                db_items = [{
                    'order_id': item.order_id, 'operation_id': item.operation_id,
                    'employee_id': item.employee_id, 'machine_id': item.machine_id,
                    'start_time': item.start, 'end_time': item.end
                } for item in current_schedule]
                database.save_schedule_transaction(db_items)
                
        elif choice == "5":
            if not orders:
                print("Ошибка: Сначала загрузите данные из базы (Пункт 2).")
            else:
                print("\nЗапуск глобальной оптимизации расписания...")
                rules = ["FIFO", "EDD", "SPT", "LPT", "WSPT"]
                best_rule, best_fine, best_schedule = None, float('inf'), []

                for r in rules:
                    sched = build_schedule(orders, machines, workers, all_ops, all_tps, r)
                    fine, count, max_d, end_t = evaluate_schedule(orders, sched)
                    print(f"-> Правило {r}: взвешенный штраф = {fine} руб., просрочено заказов = {count}")
                    if fine < best_fine:
                        best_fine, best_rule, best_schedule = fine, r, sched

                print(f"\n[РЕЗУЛЬТАТ] Лучшим оказалось правило: {best_rule} (Штраф: {best_fine} руб.)")
                active_rule, current_schedule = best_rule, best_schedule
                db_items = [{
                    'order_id': item.order_id, 'operation_id': item.operation_id,
                    'employee_id': item.employee_id, 'machine_id': item.machine_id,
                    'start_time': item.start, 'end_time': item.end
                } for item in current_schedule]
                database.save_schedule_transaction(db_items)
                
        elif choice == "6":
            if not current_schedule:
                print("Расписание ещё не рассчитано.")
            else:
                fine, count, max_d, end_t = evaluate_schedule(orders, current_schedule)
                print("\n--- КРИТЕРИИ ОЦЕНКИ РЕШЕНИЯ ---")
                print(f"Суммарный взвешенный штраф: {fine} руб.")
                print(f"Количество просроченных заказов: {count}")
                print(f"Максимальная просрочка: {max_d} ч.")
                if end_t:
                    print(f"Время окончания всех работ: {end_t.strftime('%d.%m.%Y %H:%M')}")

        elif choice == "7":
            # Использование декомпозированных SELECT-запросов
            print("\nВыбор сущности: 1 - Ресурс, 2 - Заказ")
            sub = input("Выберите тип: ")
            rec_id = int(input("Введите ID: "))
            if sub == "1":
                res = database.get_resource_by_id(rec_id)
                print(f"Найдено в БД: {res}" if res else "Запись не найдена.")
            elif sub == "2":
                ord_db = database.get_order_by_id(rec_id)
                print(f"Найдено в БД: {ord_db}" if ord_db else "Запись не найдена.")

        elif choice == "8":
            # Использование PATCH-запроса
            table = input("Введите имя таблицы (resource/order/operation): ").lower()
            rec_id = int(input("Введите ID записи: "))
            field = input("Какое поле изменить (например, name или fine или weight): ")
            val = input("Введите новое значение: ")
            
            # Приведение типов для корректной отправки в БД
            if val.replace('.', '', 1).isdigit():
                val = float(val) if '.' in val else int(val)
                
            database.patch_record(table, rec_id, {field: val})
            print("Поле успешно обновлено (Патч выполнен)!")

        elif choice == "9":
            # Использование DELETE и TRUNCATE запросов
            print("\n1 - Удалить ОДНУ запись по ID, 2 - Очистить ВСЮ таблицу")
            sub = input("Выберите действие: ")
            table = input("Введите имя таблицы (resource/order/operation/schedule_item): ").lower()
            
            if sub == "1":
                rec_id = int(input("Введите ID для удаления: "))
                database.delete_record(table, rec_id)
                print(f"Запись {rec_id} успешно удалена из {table}!")
            elif sub == "2":
                confirm = input(f"Вы точно хотите ОЧИСТИТЬ таблицу {table}? (y/n): ")
                if confirm.lower() == 'y':
                    database.clear_table(table)
                    print(f"Таблица {table} полностью очищена!")
                    
        elif choice == "0":
            print("Выход из программы.")
            break

        else:
            print("Неверный ввод. Попробуйте снова.")

if __name__ == "__main__":
    main()
