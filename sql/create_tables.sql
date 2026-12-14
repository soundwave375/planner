-- Скрипт создания таблиц базы данных системы производственного планирования

CREATE TABLE IF NOT EXISTS resource (
    id SERIAL PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    type VARCHAR(50) NOT NULL CHECK (type IN ('machine', 'employee', 'Станок', 'Сотрудник'))
);

CREATE TABLE IF NOT EXISTS process (
    id SERIAL PRIMARY KEY,
    name VARCHAR(100) NOT NULL
);

CREATE TABLE IF NOT EXISTS operation (
    id SERIAL PRIMARY KEY,
    process_id INT NOT NULL REFERENCES process(id) ON DELETE CASCADE,
    name VARCHAR(100) NOT NULL,
    sequence_number INT NOT NULL CHECK (sequence_number > 0),
    duration INT NOT NULL CHECK (duration > 0)
);

CREATE TABLE IF NOT EXISTS "order" (
    id SERIAL PRIMARY KEY,
    process_id INT NOT NULL REFERENCES process(id) ON DELETE RESTRICT,
    quantity INT NOT NULL CHECK (quantity > 0),
    date_start TIMESTAMP NOT NULL,
    deadline TIMESTAMP NOT NULL CHECK (deadline > date_start),
    fine REAL NOT NULL CHECK (fine >= 0),
    weight REAL NOT NULL CHECK (weight > 0)
);

CREATE TABLE IF NOT EXISTS schedule_item (
    id SERIAL PRIMARY KEY,
    order_id INT NOT NULL REFERENCES "order"(id) ON DELETE CASCADE,
    operation_id INT NOT NULL REFERENCES operation(id) ON DELETE CASCADE,
    employee_id INT NOT NULL REFERENCES resource(id) ON DELETE RESTRICT,
    machine_id INT NOT NULL REFERENCES resource(id) ON DELETE RESTRICT,
    start_time TIMESTAMP NOT NULL,
    end_time TIMESTAMP NOT NULL CHECK (end_time >= start_time)
);
