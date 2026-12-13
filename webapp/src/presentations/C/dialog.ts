/** Focus follows the active sheet as confirmations and media stack above capture. */
const sheets: {node: HTMLElement; lastFocused: HTMLElement}[] = [];
const focusable = 'button, input:not([type=hidden]), textarea, select, a[href], summary, [tabindex="0"]';

function options(node: HTMLElement) {
    return Array.from(node.querySelectorAll<HTMLElement>(focusable))
        .filter(control => control.tabIndex >= 0 && !control.matches(':disabled') && control.getClientRects().length && !control.closest('[hidden],[inert]'));
}

function stackChanged() {
    const active = sheets.at(-1);
    for (const sheet of sheets) sheet.node.inert = sheet !== active;
}

export function sheetFocus(node: HTMLElement, configuration: (() => void) | {back: () => void; fallback: string}) {
    const origin = document.activeElement === document.body
        ? sheets.at(-1)?.lastFocused
        : document.activeElement;
    const sheet = {node, lastFocused:node};
    const originId = origin?.getAttribute('data-nutrium-focus');
    let behavior = configuration;
    node.tabIndex = -1;
    sheets.push(sheet);
    stackChanged();

    queueMicrotask(() => {
        if (sheets.at(-1) === sheet) node.focus({preventScroll: true});
    });

    function keydown(event: KeyboardEvent) {
        if (sheets.at(-1) !== sheet || event.defaultPrevented) return;
        if (event.key === 'Escape') {
            event.preventDefault();
            if (typeof behavior === 'function') behavior();
            else behavior.back();
        }
        if (event.key !== 'Tab') return;
        const feedback = document.querySelector<HTMLElement>('.feedback-fab button');
        const controls = options(node);
        if (feedback?.getClientRects().length) controls.push(feedback);
        const index = controls.indexOf(document.activeElement as HTMLElement);
        const next = index < 0
            ? event.shiftKey ? controls.at(-1) : controls[0]
            : controls[(index + (event.shiftKey ? -1 : 1) + controls.length) % controls.length];
        event.preventDefault();
        (next ?? node).focus();
    }

    function rememberFocus(event: FocusEvent) {
        if (event.target instanceof HTMLElement) sheet.lastFocused=event.target;
    }

    node.addEventListener('focusin',rememberFocus);
    document.addEventListener('keydown', keydown);
    return {
        update(next: typeof configuration) { behavior = next; },
        destroy() {
            document.removeEventListener('keydown', keydown);
            node.removeEventListener('focusin',rememberFocus);
            sheets.splice(sheets.indexOf(sheet), 1);
            stackChanged();
            queueMicrotask(() => {
                if (node.isConnected) return;
                const current = document.activeElement;
                if (current && current !== document.body && current.isConnected) return;
                const key = originId ?? (typeof behavior === 'object' ? behavior.fallback : undefined);
                const restored = origin instanceof HTMLElement && origin.isConnected && !origin.closest('[inert]')
                    ? origin
                    : key ? document.querySelector<HTMLElement>('[data-nutrium-focus="' + CSS.escape(key) + '"]') : null;
                const active = sheets.at(-1);
                const candidate = active && !active.node.contains(restored)
                    ? active.lastFocused.isConnected ? active.lastFocused : active.node
                    : restored;
                candidate?.focus({preventScroll: true});
            });
        },
    };
}
