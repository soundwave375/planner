import io
import csv
from flask import Flask, jsonify, request, make_response, render_template
from datetime import datetime
import database
# Импортируем логику планировщика и отжига из python_try.py
from python_try import build_schedule, evaluate_schedule, plan_simulated_annealing

app = Flask(__name__)

# Дополнительный роут для главной страницы
@app.route('/', methods=['GET'])
def index():
    return render_template('index.html')

# 1. GET /api/resources — Чтение ресурсов
@app.route('/api/resources', methods=['GET'])
def get_resources():
    machines, workers, _, _, _ = database.load_data_from_db()
    result = []
    for m in machines: result.append({"id": m.id_resource, "name": m.name, "type": "machine"})
    for w in workers: result.append({"id": w.id_resource, "name": w.name, "type": "employee"})
    return jsonify(result), 200

# 2. GET /api/orders — Чтение заказов
@app.route('/api/orders', methods=['GET'])
def get_orders():
    _, _, _, _, orders = database.load_data_from_db()
    result = []
    for o in orders:
        result.append({
            "id": o.id_order, 
            "process_id": o.tp_id,
            "date_start": o.date_start.strftime('%Y-%m-%d %H:%M'),
            "deadline": o.deadline.strftime('%Y-%m-%d %H:%M'),
            "fine": o.fine, 
            "weight": o.weight
        })
    return jsonify(result), 200

# 3. POST /api/orders — Добавление заказа с валидацией
@app.route('/api/orders', methods=['POST'])
def create_order():
    data = request.json
    required = ['process_id', 'date_start', 'deadline', 'fine', 'weight']
    if not data or not all(k in data for k in required):
        return jsonify({"error": "Запрос не содержит всех обязательных полей"}), 400
        
    try:
        d_start = datetime.strptime(data['date_start'], '%Y-%m-%d %H:%M')
        d_dead = datetime.strptime(data['deadline'], '%Y-%m-%d %H:%M')
    except ValueError:
        return jsonify({"error": "Неверный формат даты. Ожидается YYYY-MM-DD HH:MM"}), 400

    if d_dead <= d_start:
        return jsonify({"error": "Срок окончания должен быть строго больше срока начала!"}), 400
        
    # В database.py метод add_order принимает 7 аргументов. Передаем quantity=1 как заглушку
    database.add_order(int(data['process_id']), 1, d_start, d_dead, float(data['fine']), float(data['weight']))
    return jsonify({"status": "Заказ успешно добавлен"}), 201

# 4. DELETE /api/orders/{id} — Удаление заказа
@app.route('/api/orders/<int:order_id>', methods=['DELETE'])
def delete_order(order_id):
    if not database.get_order_by_id(order_id):
        return jsonify({"error": f"Заказ с ID {order_id} не найден"}), 404
    database.delete_record("order", order_id)
    return jsonify({"status": f"Заказ {order_id} успешно удален"}), 200

# 5. POST /api/orders/import — Загрузка данных из CSV файла
@app.route('/api/orders/import', methods=['POST'])
def import_orders():
    if 'file' not in request.files:
        return jsonify({"error": "Файл не найден в запросе"}), 400
    
    file = request.files['file']
    if file.filename == '':
        return jsonify({"error": "Имя файла пустое"}), 400

    success_count = 0
    fail_count = 0
    errors = []

    # Открываем свежее, чистое соединение с PostgreSQL специально для этого импорта
    conn = database.get_connection()
    cursor = conn.cursor()

    try:
        file_bytes = file.stream.read()
        try:
            decoded_content = file_bytes.decode("cp1251")
        except UnicodeDecodeError:
            decoded_content = file_bytes.decode("utf-8")

        stream = io.StringIO(decoded_content)
        first_line = stream.readline()
        delim = ';' if ';' in first_line else ','
        stream.seek(0)

        reader = csv.DictReader(stream, delimiter=delim)
        
        for row_idx, row in enumerate(reader, start=1):
            try:
                process_id = int(row['process_id'])
                d_start = datetime.strptime(row['date_start'], '%Y-%m-%d %H:%M')
                d_dead = datetime.strptime(row['deadline'], '%Y-%m-%d %H:%M')
                fine = float(row['fine'])
                weight = float(row['weight'])
                
                if d_dead <= d_start:
                    raise ValueError("Срок окончания меньше или равен старту")
                
                # Делаем INSERT напрямую через открытый здесь курсор, чтобы соединение не прерывалось
                cursor.execute(
                    'INSERT INTO "order" (process_id, quantity, date_start, deadline, fine, weight) VALUES (%s, %s, %s, %s, %s, %s)',
                    (process_id, 1, d_start, d_dead, fine, weight)
                )
                success_count += 1
            except Exception as e:
                fail_count += 1
                errors.append(f"Строка {row_idx}: {str(e)}")

        # Сохраняем изменения в базе данных
        conn.commit()
        
        return jsonify({
            "uploaded": success_count,
            "rejected": fail_count,
            "reasons": errors
        }), 200

    except Exception as e:
        return jsonify({"error": f"Не удалось разобрать CSV: {str(e)}"}), 400
    finally:
        # В любом случае закрываем за собой соединение
        cursor.close()
        conn.close()

# 6. POST /api/schedule/run — Запуск планирования с параметрами отжига
@app.route('/api/schedule/run', methods=['POST'])
def run_scheduling():
    data = request.json or {}
    rule = data.get('rule', 'FIFO').upper()
    initial_temp = float(data.get('initial_temp', 1000.0))
    cooling_rate = float(data.get('cooling_rate', 0.95))
    max_iterations = int(data.get('max_iterations', 500))
    max_time = float(data.get('max_time', 10.0))
    
    machines, workers, all_ops, all_tps, orders = database.load_data_from_db()
    if not orders:
        return jsonify({"error": "В базе данных нет заказов для расчета"}), 400
        
    schedule, elapsed_time = plan_simulated_annealing(
        orders, machines, workers, all_ops, all_tps,
        initial_temp=initial_temp,
        cooling_rate=cooling_rate,
        max_iterations=max_iterations,
        max_time_sec=max_time,
        rule=rule
    )
    
    total_fine, delayed_count, _, _ = evaluate_schedule(orders, schedule)
        
    db_items = [{
        'order_id': item.order_id, 'operation_id': item.operation_id,
        'employee_id': item.employee_id, 'machine_id': item.machine_id,
        'start_time': item.start, 'end_time': item.end
    } for item in schedule]
    
    database.save_schedule_transaction(db_items)
    
    return jsonify({
        "status": "Расписание успешно рассчитано",
        "total_fine": round(total_fine, 2),
        "delayed_count": delayed_count,
        "elapsed_time": elapsed_time
    }), 200

# 7. GET /api/schedule — Просмотр расписания с серверной сортировкой
@app.route('/api/schedule', methods=['GET'])
def get_schedule():
    sort_by = request.args.get('sort_by', 'start_time')
    order = request.args.get('order', 'asc')
    rows = database.get_sorted_schedule(sort_by=sort_by, order=order)
    return jsonify(rows), 200


# 8. GET /api/schedule/export — Выгрузка результата в CSV
@app.route('/api/schedule/export', methods=['GET'])
def export_schedule():
    conn = database.get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT order_id, operation_id, employee_id, machine_id, start_time, end_time FROM schedule_item;")
    rows = cursor.fetchall()
    cursor.close()
    conn.close()
    
    if not rows:
        return jsonify({"error": "Расписание пусто, нечего экспортировать"}), 404
        
    si = io.StringIO()
    cw = csv.writer(si, delimiter=';')
    cw.writerow(['order_id', 'operation_id', 'employee_id', 'machine_id', 'start_time', 'end_time'])
    cw.writerows(rows)
    
    output = make_response(si.getvalue())
    output.headers["Content-Disposition"] = "attachment; filename=schedule_export.csv"
    output.headers["Content-type"] = "text/csv; charset=utf-8"
    return output

# 9. GET /api/schedule/timeline — Данные для временной шкалы и статистики
@app.route('/api/schedule/timeline', methods=['GET'])
def get_schedule_timeline():
    data = database.get_timeline_and_stats()
    return jsonify(data), 200

# --- ЭНДПОИНТЫ ДЛЯ ВЕБ-ИНТЕРФЕЙСА ---

@app.route('/api/resources', methods=['POST'])
def create_resource():
    data = request.json
    if not data or not data.get('name') or not data.get('type'):
        return jsonify({"error": "Укажите название и тип ресурса"}), 400
    database.add_resource(data['name'], data['type'])
    return jsonify({"status": "Ресурс добавлен"}), 201

@app.route('/api/resources/<int:res_id>', methods=['DELETE'])
def delete_resource(res_id):
    database.delete_record("resource", res_id)
    return jsonify({"status": "Ресурс удален"}), 200

@app.route('/api/products', methods=['GET'])
def get_products():
    return jsonify(database.get_all_products()), 200

@app.route('/api/processes', methods=['GET'])
def get_processes():
    return jsonify(database.get_all_processes_with_ops()), 200

@app.route('/api/processes', methods=['POST'])
def create_process():
    data = request.json
    if not data or not data.get('name') or not data.get('operations'):
        return jsonify({"error": "Укажите название изделия и хотя бы одну операцию"}), 400
    database.add_process_with_operations(data['name'], data['operations'])
    return jsonify({"status": "Техпроцесс добавлен"}), 201

@app.route('/api/processes/<int:proc_id>', methods=['DELETE'])
def delete_process(proc_id):
    database.delete_record("process", proc_id)
    return jsonify({"status": "Техпроцесс удален"}), 200


if __name__ == '__main__':
    database.init_db()
    database.load_csv_data()
    print("=== REST API СЕРВЕР ЗАПУЩЕН ===")
    app.run(debug=True, port=5000)
