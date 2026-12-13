/* Local Telegram emulation and semantic interaction relay. */
(() => {
    'use strict';
    const config = window.__labConfig;
    delete window.__labConfig;
    const RealDate = Date;
    if (config.offset) {
        function LabDate(...args) {
            if (!new.target) return new RealDate(RealDate.now() + config.offset).toString();
            return new RealDate(...(args.length ? args : [RealDate.now() + config.offset]));
        }
        Object.setPrototypeOf(LabDate, RealDate);
        LabDate.prototype = RealDate.prototype;
        LabDate.now = () => RealDate.now() + config.offset;
        window.Date = LabDate;
    }
    if (localStorage.getItem('lab.scenario') !== config.key) {
        localStorage.clear();
        localStorage.setItem('lab.scenario', config.key);
    }
    const send = (type, payload = {}) => parent.postMessage({
        type, key: config.key, design: config.design, ...payload
    }, config.parent);
    const listeners = new Map();
    let nativeBack;
    window.Telegram = {WebApp: {
        initData: config.initData,
        initDataUnsafe: {start_param: ({food: 'food', weight: 'weight', survey: 'survey'})[config.scenario]},
        platform: config.platform, version: '8.0', isActive: true, isFullscreen: true,
        safeAreaInset: {top: 0, bottom: 0, left: 0, right: 0},
        contentSafeAreaInset: {top: 0, bottom: 0, left: 0, right: 0},
        isVersionAtLeast: () => true,
        ready() {}, expand() {}, requestFullscreen() {}, disableVerticalSwipes() {},
        setHeaderColor(color) { send('chrome', {color}); },
        setBackgroundColor() {}, setBottomBarColor() {},
        enableClosingConfirmation() {}, disableClosingConfirmation() {},
        hideKeyboard() { document.activeElement?.blur(); },
        close() { send('notice', {message: 'Приложение запросило закрытие.'}); },
        openLink(url) { send('notice', {message: 'Внешняя ссылка: ' + url}); },
        BackButton: {
            show() { send('back', {visible: true}); },
            hide() { send('back', {visible: false}); },
            onClick(callback) { nativeBack = callback; }, offClick() { nativeBack = undefined; }
        },
        onEvent(name, fn) {
            if (!listeners.has(name)) listeners.set(name, new Set());
            listeners.get(name).add(fn);
        },
        offEvent(name, fn) { listeners.get(name)?.delete(fn); }
    }};

    const controls = 'button,input,textarea,select,[role="button"],[role="switch"],[role="radio"],[role="checkbox"],[role="tab"],[role="slider"],a[href]';
    const clean = value => String(value || '').replace(/\s+/g, ' ').trim().toLowerCase();
    const screen = () => [...document.querySelectorAll('[data-nutrium-screen]')]
        .find(node => node.getClientRects().length > 0 && !node.closest('[hidden]'))
        ?.getAttribute('data-nutrium-screen') || '';
    function visible(el) {
        const node = el.matches('input[type="radio"],input[type="checkbox"]')
            ? el.closest('label') || el : el;
        return node.getClientRects().length > 0 &&
            getComputedStyle(node).visibility !== 'hidden' &&
            !node.closest('[inert],[hidden],[aria-hidden="true"]');
    }
    function dialog(el) {
        const node = el.closest('[role="dialog"]');
        return node ? clean(node.getAttribute('aria-label') ||
            node.querySelector('h1,h2,h3')?.textContent) : '';
    }
    function names(el) {
        const result = [el.getAttribute('aria-label'), el.getAttribute('title')];
        if (el.getAttribute('aria-labelledby')) {
            result.push(el.getAttribute('aria-labelledby').split(/\s+/)
                .map(id => document.getElementById(id)?.textContent || '').join(' '));
        }
        if (el.matches('input,textarea,select')) {
            result.push(...Array.from(el.labels || [], label => label.innerText || label.textContent));
            result.push(el.getAttribute('placeholder'));
        } else {
            result.push(el.innerText || el.textContent);
        }
        const values = [...new Set(result.map(clean).filter(Boolean))];
        if (el.matches('button') && ['запись еды', ''].includes(dialog(el)) &&
            values.some(value => value === 'распознать' || value === 'отправить') &&
            el.closest('[class*="composer"]')) values.push('lab:recognize');
        return values;
    }
    function descriptor(el) {
        return {
            action: el.getAttribute('data-nutrium-action'),
            focus: el.getAttribute('data-nutrium-focus'),
            names: names(el), tag: el.tagName,
            inputType: el instanceof HTMLInputElement ? el.type : '',
            screen: screen(), dialog: dialog(el),
        };
    }
    function compatible(el, spec, kind) {
        if (kind === 'input' || kind === 'change') {
            return el.tagName === spec.tag &&
                (!(el instanceof HTMLInputElement) || el.type === spec.inputType);
        }
        return !el.matches('textarea,select,input:not([type="radio"]):not([type="checkbox"]):not([type="button"]):not([type="submit"])');
    }
    function candidates(spec, kind) {
        let nodes = [...document.querySelectorAll(controls)].filter(el => visible(el) && compatible(el, spec, kind));
        if (spec.dialog) {
            nodes = nodes.filter(el => dialog(el) === spec.dialog);
        } else {
            nodes = nodes.filter(el => !dialog(el));
        }
        if (spec.action) {
            const matches = nodes.filter(el => el.getAttribute('data-nutrium-action') === spec.action);
            if (matches.length) return matches;
        }
        if (spec.focus) {
            const matches = nodes.filter(el => el.getAttribute('data-nutrium-focus') === spec.focus);
            if (matches.length) return matches;
        }
        let matches = nodes.filter(el => names(el).some(name => spec.names.includes(name)));
        if (!matches.length && kind === 'click') {
            // Some presentations arrange the amount, energy and macro labels
            // of the very same diary entry in different orders.
            const signature = name => name.split(/\s+/).sort().join(' ');
            const longer = spec.names.filter(name => name.length > 35).map(signature);
            matches = nodes.filter(el => names(el).some(name => longer.includes(signature(name))));
        }
        // Prefer the same control type where both a button and a choice have
        // the same name. Avoid arbitrary guesses when multiple remain.
        const same = matches.filter(el => el.tagName === spec.tag &&
            (!(el instanceof HTMLInputElement) || el.type === spec.inputType));
        return same.length ? same : matches;
    }
    function describe(el, kind) {
        const spec = descriptor(el);
        const matches = candidates(spec, kind);
        return {...spec, index: matches.indexOf(el), count: matches.length};
    }
    function transmit(event, kind, el) {
        if (!event.isTrusted || !ready || !el) return;
        const spec = describe(el, kind);
        if (!spec.action && !spec.focus && !spec.names.length) {
            send('notice', {message: 'Не удалось определить элемент для синхронизации.'});
            return;
        }
        send('interaction', {interaction: {
            kind, spec, value: el.value,
            checked: el instanceof HTMLInputElement ? el.checked : undefined
        }});
    }
    let ready = false;
    document.addEventListener('click', event => {
        const el = event.target instanceof Element ? event.target.closest(controls) : null;
        if (!el || el.matches('textarea,select,input:not([type="radio"]):not([type="checkbox"]):not([type="button"]):not([type="submit"])')) return;
        // File chooser and external links require a real user gesture in each
        // frame; never open a second picker or external destination.
        if (el.matches('a[href]')) return;
        transmit(event, 'click', el);
    }, true);
    const editedAt = new WeakMap();
    for (const kind of ['input', 'change']) {
        document.addEventListener(kind, event => {
            const el = event.target;
            if (!(el instanceof Element) || !el.matches('input,textarea,select') ||
                el.matches('input[type="radio"],input[type="checkbox"]')) return;
            if (el.matches('input[type="file"]')) {
                if (event.isTrusted) send('notice', {message: 'Файлы и разрешения проверяются отдельно в каждом окне.'});
                return;
            }
            if (el instanceof HTMLSelectElement && kind === 'input') return;
            // Textarea edits are already delivered by input. A native change
            // can arrive after the capture dialog has transitioned away.
            if (el instanceof HTMLTextAreaElement && kind === 'change') return;
            if (kind === 'input') editedAt.set(el, {screen: screen(), dialog: dialog(el)});
            if (kind === 'change') {
                const before = editedAt.get(el);
                if (!visible(el) || before && (before.screen !== screen() || before.dialog !== dialog(el))) return;
            }
            transmit(event, kind, el);
        }, true);
    }
    const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
    async function waitFor(get, timeout = 10000) {
        const end = performance.now() + timeout;
        do {
            const result = get();
            if (result) return result;
            await delay(50);
        } while (performance.now() < end);
        return null;
    }
    const enabled = el => !el.matches(':disabled,[aria-disabled="true"]');
    async function replay(interaction) {
        if (interaction.kind === 'back') {
            nativeBack?.();
            return;
        }
        const {spec, kind, value, checked} = interaction;
        const label = spec.names[0] || spec.action || spec.focus || 'элемент';
        const el = await waitFor(() => {
            if (spec.screen && screen() !== spec.screen) return null;
            const matches = candidates(spec, kind);
            const match = matches.length === 1 ? matches[0]
                : matches.length === spec.count && spec.index >= 0 ? matches[spec.index] : null;
            return match && enabled(match) ? match : null;
        });
        if (!el) throw new Error('Не найден доступный элемент: ' + label);
        if (kind === 'click') {
            if (el.matches('input[type="radio"],input[type="checkbox"]') && el.checked === checked) return;
            el.click();
        } else {
            // Use the native setter so Svelte sees the actual new field value.
            const prototype = el instanceof HTMLInputElement ? HTMLInputElement.prototype
                : el instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLSelectElement.prototype;
            Object.getOwnPropertyDescriptor(prototype, 'value').set.call(el, value);
            el.dispatchEvent(new Event(kind, {bubbles: true}));
        }
    }
    let queue = Promise.resolve();
    window.addEventListener('message', event => {
        if (event.source !== parent || event.origin !== config.parent || event.data?.key !== config.key) return;
        const message = event.data;
        if (message.type !== 'replay') return;
        queue = queue.then(async () => {
            try {
                await replay(message.interaction);
                send('ack', {id: message.id});
            } catch (error) {
                send('ack', {id: message.id, error: error.message});
            }
        });
    });
    async function start() {
        const active = await waitFor(() => document.documentElement.dataset.nutriumRenderer === config.design &&
            !document.querySelector('.nutrium-startup') && screen(), 30000);
        if (!active) {
            send('failure', {message: 'Не удалось открыть приложение.'});
            return;
        }
        const destination = ({stats: 'статистика', settings: 'настройки'})[config.scenario];
        if (destination) {
            try {
                await replay({kind: 'click', spec: {names: [destination], screen: 'diary', tag: 'BUTTON', count: 1}});
                if (!await waitFor(() => screen() === config.scenario, 15000)) throw Error('Экран не открылся');
            } catch (error) {
                send('failure', {message: error.message});
                return;
            }
        }
        const expectedDialog = ({food: 'запись еды', weight: 'запись веса'})[config.scenario];
        if (expectedDialog && !await waitFor(() => [...document.querySelectorAll('[role="dialog"]')]
            .some(el => visible(el) && dialog(el) === expectedDialog), 15000)) {
            send('failure', {message: 'Не открылся диалог: ' + expectedDialog});
            return;
        }
        ready = true;
        send('ready', {screen: screen()});
        let last = screen();
        setInterval(() => {
            const next = screen();
            if (next !== last) { last = next; send('screen', {screen: next}); }
        }, 200);
    }
    void start();
})();
