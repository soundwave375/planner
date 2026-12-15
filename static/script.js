let timelineInstance = null;
let currentSortBy = 'start_time';
let currentSortOrder = 'asc';

// Переключение вкладок
function showTab(tabName, btn) {
    document.querySelectorAll('.page-section').forEach(el => el.classList.remove('active'));
    document.querySelectorAll('.nav-link').forEach(el => el.classList.remove('active'));
    document.getElementById('tab-' + tabName).classList.add('active');
    btn.classList.add('active');

    if (tabName === 'resources') loadResources();
    if (tabName === 'orders') { loadOrders(); loadProductsDropdown(); }
    if (tabName === 'processes') loadProcesses();
    if (tabName === 'planning') loadSchedule();
}

// --- 1. РЕСУРСЫ ---
async function loadResources() {
    const res = await fetch('/api/resources');
    const data = await res.json();
    const tbody = document.getElementById('table-resources');
    tbody.innerHTML = data.map(r => `
        <tr>
            <td>${r.id}</td>
            <td>${r.name}</td>
            <td>${r.type === 'machine' ? 'Станок' : 'Сотрудник'}</td>
            <td><button class="btn btn-danger btn-sm" onclick="deleteResource(${r.id})">Удалить</button></td>
        </tr>
    `).join('');
}

async function addResource(e) {
    e.preventDefault();
    const name = document.getElementById('res-name').value.trim();
    const type = document.getElementById('res-type').value;
    if (!name) return;

    await fetch('/api/resources', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({name, type})
    });
    document.getElementById('form-resource').reset();
    loadResources();
}

async function deleteResource(id) {
    await fetch(`/api/resources/${id}`, {method: 'DELETE'});
    loadResources();
}

// --- 2. ЗАКАЗЫ И ИМПОРТ ---
async function loadProductsDropdown() {
    const res = await fetch('/api/products');
    const data = await res.json();
    const select = document.getElementById('ord-product');
    select.innerHTML = data.map(p => `<option value="${p.id}">${p.id} — ${p.name}</option>`).join('');
}

async function loadOrders() {
    const res = await fetch('/api/orders');
    const data = await res.json();
    const tbody = document.getElementById('table-orders');
    tbody.innerHTML = data.map(o => `
        <tr>
            <td>${o.id}</td>
            <td>${o.process_id}</td>
            <td>${o.date_start}</td>
            <td>${o.deadline}</td>
            <td>${o.fine}</td>
            <td>${o.weight}</td>
            <td><button class="btn btn-danger btn-sm" onclick="deleteOrder(${o.id})">Удалить</button></td>
        </tr>
    `).join('');
}

async function addOrder(e) {
    e.preventDefault();
    const startVal = document.getElementById('ord-start').value.replace('T', ' ');
    const deadVal = document.getElementById('ord-deadline').value.replace('T', ' ');
    
    if (deadVal <= startVal) {
        alert('Дедлайн должен быть позже даты старта!');
        return;
    }

    const payload = {
        process_id: parseInt(document.getElementById('ord-product').value),
        quantity: parseInt(document.getElementById('ord-qty').value),
        date_start: startVal,
        deadline: deadVal,
        fine: parseFloat(document.getElementById('ord-fine').value),
        weight: parseFloat(document.getElementById('ord-weight').value)
    };

    const res = await fetch('/api/orders', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(payload)
    });
    if (res.ok) {
        loadOrders();
    } else {
        const err = await res.json();
        alert(err.error || 'Ошибка добавления');
    }
}

async function deleteOrder(id) {
    await fetch(`/api/orders/${id}`, {method: 'DELETE'});
    loadOrders();
}

async function importCSV() {
    const fileInput = document.getElementById('csv-file');
    if (!fileInput.files.length) {
        alert('Выберите CSV-файл!');
        return;
    }
    const formData = new FormData();
    formData.append('file', fileInput.files.item(0));

    const res = await fetch('/api/orders/import', { method: 'POST', body: formData });
    const data = await res.json();
    const box = document.getElementById('import-result');

    if (res.ok) {
        let reasonsHtml = data.reasons && data.reasons.length 
            ? `<br><small class="text-danger">Причины отклонения: ${data.reasons.join('; ')}</small>` 
            : '';
        box.innerHTML = `<div class="alert alert-secondary mb-0">Добавлено строк: <b>${data.uploaded}</b>, отклонено: <b>${data.rejected}</b>${reasonsHtml}</div>`;
        loadOrders();
    } else {
        box.innerHTML = `<div class="alert alert-danger mb-0">${data.error}</div>`;
    }
}

// --- 3. ТЕХПРОЦЕССЫ ---
async function loadProcesses() {
    const res = await fetch('/api/processes');
    const data = await res.json();
    const tbody = document.getElementById('table-processes');
    tbody.innerHTML = data.map(p => {
        const opsText = p.operations.map(op => `${op.sequence_number}. ${op.name} (${op.duration} ч)`).join(', ');
        return `
            <tr>
                <td>${p.id}</td>
                <td>${p.name}</td>
                <td>${opsText || 'Нет операций'}</td>
                <td><button class="btn btn-danger btn-sm" onclick="deleteProcess(${p.id})">Удалить</button></td>
            </tr>
        `;
    }).join('');
}

async function addProcess(e) {
    e.preventDefault();
    const name = document.getElementById('proc-name').value.trim();
    const opsRaw = document.getElementById('proc-ops').value.trim();
    
    // Разбираем строку вида "Токарная:2, Фрезерная:3" в массив операций по порядку
    const operations = opsRaw.split(',').map(item => {
        const [opName, opDur] = item.split(':');
        return {
            name: (opName || '').trim(),
            duration: parseInt(opDur) || 1
        };
    }).filter(op => op.name.length > 0);

    if (!operations.length) {
        alert('Укажите хотя бы одну операцию в формате Название:Часы');
        return;
    }

    await fetch('/api/processes', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({ name, operations })
    });
    document.getElementById('form-process').reset();
    loadProcesses();
}


async function deleteProcess(id) {
    await fetch(`/api/processes/${id}`, {method: 'DELETE'});
    loadProcesses();
}

// --- 4. ПЛАНИРОВАНИЕ ---
async function runPlanning(e) {
    e.preventDefault();
    const btn = document.getElementById('btn-run');
    btn.disabled = true;
    btn.textContent = 'Идёт расчёт...';

    const payload = {
        rule: document.getElementById('plan-rule').value,
        initial_temp: parseFloat(document.getElementById('plan-temp').value),
        cooling_rate: parseFloat(document.getElementById('plan-alpha').value),
        max_iterations: parseInt(document.getElementById('plan-iter').value),
        max_time: parseFloat(document.getElementById('plan-time').value)
    };

    try {
        const res = await fetch('/api/schedule/run', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify(payload)
        });
        const data = await res.json();
        if (res.ok) {
            document.getElementById('metrics-panel').style.removeProperty('display');
            document.getElementById('m-fine').textContent = data.total_fine;
            document.getElementById('m-delayed').textContent = data.delayed_count;
            document.getElementById('m-time').textContent = data.elapsed_time;
            await loadSchedule();
        } else {
            alert(data.error || 'Ошибка расчёта');
        }
    } finally {
        btn.disabled = false;
        btn.textContent = 'Запустить расчёт';
    }
}

async function loadSchedule() {
    const res = await fetch(`/api/schedule?sort_by=${currentSortBy}&order=${currentSortOrder}`);
    const data = await res.json();
    const tbody = document.getElementById('table-schedule');
    if (!Array.isArray(data)) return;

    tbody.innerHTML = data.map(row => `
        <tr class="${row.is_overdue ? 'table-danger' : ''}">
            <td>${row.order_id}</td>
            <td>${row.operation_name}</td>
            <td>${row.employee_name}</td>
            <td>${row.machine_name}</td>
            <td>${row.start_time}</td>
            <td>${row.end_time}</td>
        </tr>
    `).join('');
    await loadTimeline();
}

function sortSchedule(column) {
    if (currentSortBy === column) {
        currentSortOrder = currentSortOrder === 'asc' ? 'desc' : 'asc';
    } else {
        currentSortBy = column;
        currentSortOrder = 'asc';
    }
    loadSchedule();
}

async function loadTimeline() {
    const res = await fetch('/api/schedule/timeline');
    const data = await res.json();
    if (!data || !data.stats) return;

    // Обновляем статистику над шкалой
    const panel = document.getElementById('metrics-panel');
    panel.style.removeProperty('display');
    document.getElementById('m-fine').textContent = data.stats.total_fine;
    document.getElementById('m-delayed').textContent = data.stats.delayed_count;
    document.getElementById('m-last-end').textContent = data.stats.last_end;

    const utilBox = document.getElementById('m-utilization');
    if (data.stats.utilization && data.stats.utilization.length > 0) {
        const utilBadges = data.stats.utilization
            .map(u => `<span style="display:inline-block; background:#fff; border:1px solid #b6effb; padding:2px 8px; border-radius:4px; margin:2px 4px 2px 0;">${u.name}: <b>${u.percent}%</b></span>`)
            .join('');
        utilBox.innerHTML = `<strong>Загрузка ресурсов:</strong><br>${utilBadges}`;
    } else {
        utilBox.innerHTML = '';
    }

    // Отрисовка vis.js Timeline
    const container = document.getElementById('timeline-container');
    const groups = new vis.DataSet(data.groups);
    const items = new vis.DataSet(data.items);

    const options = {
        stack: false,
        orientation: 'top',
        zoomable: true,
        moveable: true,
        tooltip: {
            followMouse: true,
            overflowMethod: 'cap'
        },
        margin: {
            item: 6,
            axis: 5
        }
    };

    if (timelineInstance) {
        timelineInstance.destroy();
    }
    timelineInstance = new vis.Timeline(container, items, groups, options);
}


// Загружаем ресурсы при открытии страницы
loadResources();