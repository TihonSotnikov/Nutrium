/* The dashboard controls four independent, same-scenario app sessions. */
const $ = id => document.getElementById(id);
const designs = ['A', 'B', 'C', 'D'];
const names = {A: 'Neo-brutalism Classic', B: 'Neo-brutalism Minimal', C: 'Classic iOS', D: 'Material 3'};
const pane = {};
const events = [];
const pending = new Map();
let scenarioKey = '', revision = '', resetting = false, offset = 0, serial = 0, lastReset = 0;
const devices = $('devices');
const zone = Intl.DateTimeFormat().resolvedOptions().timeZone || 'Europe/Moscow';

function status(message, error = false) {
    $('status').textContent = message;
    $('status').parentElement.classList.toggle('error', error);
}
function log(message, error = false) {
    const item = {time: new Date().toISOString(), message, error};
    events.push(item);
    if (events.length > 200) events.shift();
    const li = document.createElement('li');
    li.textContent = new Date(item.time).toLocaleTimeString('ru-RU') + ' · ' + message;
    li.classList.toggle('error', error);
    $('events').prepend(li);
    if ($('events').children.length > 200) $('events').lastElementChild.remove();
    $('log-count').textContent = '(' + events.length + ')';
}
function paneStatus(design, text, error = false) {
    pane[design].status.textContent = text;
    pane[design].status.classList.toggle('error', error);
}
for (const design of designs) {
    const node = document.createElement('article');
    node.className = 'device';
    node.dataset.design = design;
    node.innerHTML = '<div class="device-bar"><div class="design-name"></div>' +
        '<div class="device-status" role="status">Загрузка</div>' +
        '<div class="device-actions"><button type="button" class="native-back" title="Назад в Telegram">‹</button>' +
        '<button type="button" class="focus-design" title="Развернуть оформление">⛶</button></div></div>' +
        '<div class="viewport"><div class="frame-inner"><iframe></iframe>' +
        '<div class="keyboard" aria-hidden="true" hidden></div></div></div>';
    node.querySelector('.design-name').textContent = design;
    const name = document.createElement('small');
    name.textContent = names[design];
    node.querySelector('.design-name').append(name);
    const frame = node.querySelector('iframe');
    frame.title = 'Оформление ' + design;
    frame.setAttribute('allow', 'camera; microphone');
    frame.setAttribute('referrerpolicy', 'no-referrer');
    const keyboard = node.querySelector('.keyboard');
    for (const keys of ['ЙЦУКЕНГШЩЗХ', 'ФЫВАПРОЛДЖЭ', 'ЯЧСМИТЬБЮ', '123|Пробел|↵']) {
        const row = document.createElement('div');
        row.className = 'key-row';
        for (const key of keys.includes('|') ? keys.split('|') : keys) {
            const span = document.createElement('span');
            span.className = 'key' + (key === 'Пробел' ? ' space' : '');
            span.textContent = key;
            row.append(span);
        }
        keyboard.append(row);
    }
    node.querySelector('.native-back').setAttribute('aria-label', 'Назад · ' + design);
    node.querySelector('.native-back').onclick = () => relay(design, {kind: 'back'}, true);
    node.querySelector('.focus-design').setAttribute('aria-label', 'Развернуть ' + design);
    node.querySelector('.focus-design').onclick = () => {
        $('layout').value = $('layout').value === design ? 'row' : design;
        resize();
    };
    pane[design] = {node, frame, keyboard, viewport: node.querySelector('.viewport'),
        inner: node.querySelector('.frame-inner'), status: node.querySelector('.device-status'),
        origin: '', screen: '', ready: false, error: false};
    devices.append(node);
}

function resize() {
    const [width, height] = $('device').value.split('x').map(Number);
    const layout = $('layout').value;
    const single = designs.includes(layout);
    devices.dataset.layout = single ? 'single' : layout;
    for (const design of designs) {
        pane[design].node.hidden = single && layout !== design;
    }
    // Fit the actual grid cells, reserving their headings and phone borders.
    // All visible phones use the same scale, including when a status wraps.
    const scale = Math.max(.01, Math.min(1, ...designs.filter(design => !pane[design].node.hidden).map(design => {
        const {node} = pane[design];
        const bar = node.querySelector('.device-bar');
        const gap = parseFloat(getComputedStyle(node).rowGap) || 0;
        return Math.min((node.clientWidth - 10) / width,
            (node.clientHeight - bar.offsetHeight - gap - 10) / height);
    })));
    for (const design of designs) {
        const p = pane[design];
        const keyboardHeight = $('keyboard').checked ? 282 : 0;
        p.viewport.style.width = (width * scale + 10) + 'px';
        p.viewport.style.height = (height * scale + 10) + 'px';
        p.inner.style.width = width + 'px';
        p.inner.style.height = height + 'px';
        p.inner.style.transform = 'scale(' + scale + ')';
        p.frame.style.width = width + 'px';
        p.frame.style.height = (height - keyboardHeight) + 'px';
        p.keyboard.hidden = !keyboardHeight;
    }
}
const layoutObserver = new ResizeObserver(resize);
layoutObserver.observe(devices);
for (const design of designs) layoutObserver.observe(pane[design].node.querySelector('.device-bar'));
window.addEventListener('resize', resize);
for (const id of ['device', 'layout', 'keyboard']) $(id).onchange = resize;

async function post(path, body) {
    const result = await fetch(path, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
    if (!result.ok) throw new Error('Стенд вернул ошибку ' + result.status);
    return result.json();
}
async function reset() {
    if (resetting) return;
    resetting = true;
    devices.dataset.loading = 'true';
    $('reset').disabled = $('scenario').disabled = $('platform').disabled = true;
    status('Подготавливаем четыре независимых аккаунта…');
    for (const design of designs) {
        pane[design].ready = false;
        paneStatus(design, 'Подготовка…');
    }
    pending.clear();
    try {
        const response = await post('/lab/reset', {
            scenario: $('scenario').value, platform: $('platform').value, zone, offset
        });
        scenarioKey = response.key;
        lastReset = Date.now();
        $('network').value = 'normal';
        $('recognition').value = 'success';
        for (const design of designs) {
            const p = pane[design];
            p.ready = false;
            p.error = false;
            p.screen = '';
            p.origin = new URL(response.frames[design]).origin;
            p.frame.src = response.frames[design];
            paneStatus(design, 'Загрузка…');
        }
        log('Сценарий: ' + $('scenario').selectedOptions[0].textContent);
        status('Открываем приложение…');
    } catch (error) {
        delete devices.dataset.loading;
        for (const design of designs) {
            pane[design].error = true;
            paneStatus(design, 'Ошибка подготовки', true);
        }
        status(error.message, true);
        log(error.message, true);
    } finally {
        resetting = false;
        $('reset').disabled = $('scenario').disabled = $('platform').disabled = false;
    }
}
for (const id of ['reset', 'scenario', 'platform']) $(id)[id === 'reset' ? 'onclick' : 'onchange'] = reset;
async function configure() {
    try {
        await post('/lab/config', {network: $('network').value, recognition: $('recognition').value});
        log('Окружение: ' + $('network').selectedOptions[0].textContent + ' · ' + $('recognition').selectedOptions[0].textContent);
    } catch (error) {
        status(error.message, true);
    }
}
$('network').onchange = $('recognition').onchange = configure;
function clockValue(time) {
    const local = new Date(time);
    return new Date(time - local.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
}
$('clock').value = clockValue(Date.now());
$('apply-clock').onclick = () => {
    const value = new Date($('clock').value).getTime();
    if (!Number.isFinite(value) || Math.abs(value - Date.now()) > 365 * 86400000) {
        status('Выберите дату в пределах одного года от текущей.', true);
        return;
    }
    offset = Math.round((value - Date.now()) / 1000);
    void reset();
};
$('real-clock').onclick = () => {
    offset = 0;
    $('clock').value = clockValue(Date.now());
    void reset();
};

function relay(source, interaction, includeSource = false) {
    if (!scenarioKey || resetting || !pane[source].ready) return;
    const targets = $('sync').checked
        ? designs.filter(d => (includeSource || d !== source) && pane[d].ready && !pane[d].error)
        : includeSource ? [source] : [];
    const label = interaction.kind === 'back' ? 'Назад'
        : interaction.spec.action || interaction.spec.names[0] || interaction.spec.focus;
    if (interaction.kind !== 'input') log(source + ' · ' + label + (targets.length ? ' → ' + targets.join(', ') : ''));
    for (const design of targets) {
        const p = pane[design];
        const id = ++serial;
        pending.set(id, {design, label, time: Date.now()});
        p.frame.contentWindow.postMessage({type: 'replay', key: scenarioKey, id, interaction}, p.origin);
    }
}
$('sync').onchange = () => {
    log($('sync').checked ? 'Синхронизация включена' : 'Синхронизация выключена');
    if ($('sync').checked) status('Действия синхронизируются; для одинаковых исходных данных можно сбросить сценарий.');
    else status('Независимый режим: каждое оформление можно тестировать отдельно.');
};
window.addEventListener('message', event => {
    const message = event.data;
    if (resetting || !message || message.key !== scenarioKey || !designs.includes(message.design)) return;
    const design = message.design, p = pane[design];
    if (event.source !== p.frame.contentWindow || event.origin !== p.origin) return;
    if (message.type === 'ready') {
        p.ready = true;
        p.screen = message.screen;
        paneStatus(design, 'Готово');
        if (designs.every(d => pane[d].ready || pane[d].error)) {
            delete devices.dataset.loading;
            if (designs.every(d => pane[d].ready)) status('Готово · ' + ($('sync').checked ? 'действия синхронизируются' : 'независимые окна'));
        }
    } else if (message.type === 'screen') {
        p.screen = message.screen;
    } else if (message.type === 'chrome') {
        p.viewport.style.borderColor = '#28352e';
    } else if (message.type === 'back') {
        p.node.querySelector('.native-back').disabled = !message.visible;
    } else if (message.type === 'interaction') {
        relay(design, message.interaction);
    } else if (message.type === 'ack') {
        const item = pending.get(message.id);
        if (!item || item.design !== design) return;
        pending.delete(message.id);
        if (message.error) {
            p.error = true;
            paneStatus(design, 'Расхождение', true);
            log(design + ' · ' + message.error, true);
            status('Оформление ' + design + ': ' + message.error + '. Можно проверить его отдельно или сбросить сценарий.', true);
        }
    } else if (message.type === 'failure') {
        p.error = true;
        paneStatus(design, message.message, true);
        log(design + ' · ' + message.message, true);
        status('Не удалось подготовить оформление ' + design + '.', true);
        if (designs.every(d => pane[d].ready || pane[d].error)) delete devices.dataset.loading;
    } else if (message.type === 'notice') {
        log(design + ' · ' + message.message);
    }
});
setInterval(() => {
    for (const [id, item] of pending) {
        if (Date.now() - item.time < 30000) continue;
        pending.delete(id);
        pane[item.design].error = true;
        paneStatus(item.design, 'Нет ответа', true);
        log(item.design + ' · Нет ответа: ' + item.label, true);
        status('Нет ответа от оформления ' + item.design + '. Сбросьте сценарий или продолжите отдельно.', true);
    }
    if (lastReset && Date.now() - lastReset > 40000) {
        for (const design of designs) if (!pane[design].ready && !pane[design].error) {
            pane[design].error = true;
            paneStatus(design, 'Не загрузилось', true);
            log(design + ' · Превышено время запуска', true);
        }
        delete devices.dataset.loading;
    }
}, 1000);

function download(blob, name) {
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url; link.download = name; link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
}
function report() {
    return {
        created: new Date().toISOString(), scenario: $('scenario').value, device: $('device').value,
        platform: $('platform').value, network: $('network').value, recognition: $('recognition').value,
        clockOffsetSeconds: offset, keyboard: $('keyboard').checked, sync: $('sync').checked,
        designs: Object.fromEntries(designs.map(d => [d, {screen: pane[d].screen, ready: pane[d].ready, error: pane[d].error}])),
        revision, notes: $('bug-notes').value, events: [...events]
    };
}
const reportName = () => 'nutrium-lab-' + new Date().toISOString().replace(/[:.]/g, '-');
$('diagnostics').onclick = () => $('bug-dialog').showModal();
$('save-bug').onclick = () => {
    download(new Blob([JSON.stringify(report(), null, 2)], {type: 'application/json'}), reportName() + '.json');
    $('bug-status').textContent = 'Отчёт сохранён.';
};
$('capture-bug').onclick = async () => {
    if (!navigator.mediaDevices?.getDisplayMedia) {
        $('bug-status').textContent = 'Браузер не поддерживает снимок вкладки. Используйте системный скриншот.';
        return;
    }
    let stream;
    try {
        const details = report();
        const name = reportName();
        $('bug-dialog').close();
        stream = await navigator.mediaDevices.getDisplayMedia({video: true, audio: false, preferCurrentTab: true});
        const video = document.createElement('video');
        video.srcObject = stream;
        await video.play();
        const canvas = document.createElement('canvas');
        canvas.width = video.videoWidth; canvas.height = video.videoHeight;
        canvas.getContext('2d').drawImage(video, 0, 0);
        await new Promise(resolve => canvas.toBlob(blob => {
            if (blob) download(blob, name + '.png');
            resolve();
        }, 'image/png'));
        download(new Blob([JSON.stringify(details, null, 2)], {type: 'application/json'}), name + '.json');
        status('Снимок и отчёт сохранены.');
    } catch (error) {
        status('Снимок не сохранён: ' + error.message, true);
    } finally {
        stream?.getTracks().forEach(track => track.stop());
    }
};

// The build watcher writes a new index only after a successful compilation.
// Reload the real Mini App in all frames, retaining the synthetic accounts.
async function checkRevision() {
    try {
        const response = await fetch('/lab/revision', {cache: 'no-store'});
        if (!response.ok) throw new Error('Lab revision unavailable');
        const result = await response.json();
        const indicator = $('revision');
        indicator.title = result.checkout + '\n' + new Date(result.built_at).toLocaleString('ru-RU');
        indicator.classList.toggle('error', result.backend_changed || result.frontend_stale);
        if (result.backend_changed || result.frontend_stale) {
            indicator.textContent = result.backend_changed ? 'Python или зависимости изменились · перезапустите Lab' : 'Сборка устарела · проверьте пересборку в Terminal';
            return;
        }
        if (revision && revision !== result.revision && scenarioKey && !resetting) {
            status('Новая сборка · обновляем приложения…');
            log('Обновление сборки');
            pending.clear();
            lastReset = Date.now();
            devices.dataset.loading = 'true';
            for (const design of designs) {
                const p = pane[design];
                p.ready = false; p.error = false;
                paneStatus(design, 'Обновление…');
                const url = new URL(p.frame.src);
                url.searchParams.set('build', result.revision);
                p.frame.src = url.toString();
            }
        }
        revision = result.revision;
        indicator.textContent = 'Сборка ' + revision.slice(0, 8);
    } catch {
        $('revision').classList.add('error');
        $('revision').textContent = 'Не удалось проверить актуальность сборки';
    }
}
void checkRevision();
setInterval(checkRevision, 3000);
resize();
void reset();
