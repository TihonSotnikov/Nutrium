import {tick} from 'svelte';

const focusable = 'button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled), a[href], summary, [tabindex="0"]';
type Layer = {
    node: HTMLElement;
    returnTo: HTMLElement[];
    resume?: HTMLElement;
    close?: () => void;
};
const stack: Layer[] = [];
let lastControl: HTMLElement | null = null;

export function clearDialogTrigger() {
    lastControl = null;
}

function isAvailable(element: HTMLElement) {
    return element.isConnected && element.tabIndex >= 0
        && !element.matches(':disabled') && !element.closest('[inert],[hidden]')
        && element.getClientRects().length > 0;
}

export function rememberDialogTrigger(event: Event) {
    if (!(event.target instanceof Element)) return;
    const control = event.target.closest<HTMLElement>(focusable);
    if (control && isAvailable(control)) lastControl = control;
}

function syncLayers() {
    const top = stack.at(-1);
    for (const layer of stack) {
        layer.node.inert = layer !== top;
        if (layer === top) layer.node.setAttribute('aria-modal', 'true');
        else layer.node.removeAttribute('aria-modal');
    }
}

export function handleDialogKeydown(event: KeyboardEvent) {
    const top = stack.at(-1);
    if (!top || event.defaultPrevented) return;
    if (event.key === 'Escape' && top.close && !event.isComposing) {
        event.preventDefault();
        top.close();
        return;
    }
    if (event.key !== 'Tab') return;

    const controls = Array.from(top.node.querySelectorAll<HTMLElement>(focusable)).filter(isAvailable);
    const first = controls[0];
    const last = controls.at(-1);
    const active = document.activeElement;
    if (!first || !last) {
        event.preventDefault();
        top.node.focus({preventScroll: true});
    } else if (!controls.some(control => control === active) || (event.shiftKey ? active === first : active === last)) {
        event.preventDefault();
        (event.shiftKey ? last : first).focus();
    }
}

/** Focus the surface without summoning the software keyboard. */
export function dialogFocus(node: HTMLElement, close?: () => void) {
    const previous = stack.at(-1);
    const active = document.activeElement;
    const returnTo = [
        lastControl,
        active instanceof HTMLElement ? active : null,
        previous?.resume ?? null,
        ...(previous?.returnTo ?? []),
    ].filter((control): control is HTMLElement => control !== null);
    if (previous) previous.resume = returnTo.find(control => previous.node.contains(control));

    const layer: Layer = {node, returnTo, close};
    stack.push(layer);
    node.tabIndex = -1;
    node.toggleAttribute('data-nutrium-nested', !!previous);
    syncLayers();
    void tick().then(() => {
        if (stack.at(-1) === layer && !node.contains(document.activeElement)) {
            node.focus({preventScroll: true});
        }
    });

    return {
        update(next?: () => void) {
            layer.close = next;
        },
        destroy() {
            const wasTop = stack.at(-1) === layer;
            stack.splice(stack.indexOf(layer), 1);
            syncLayers();
            if (!wasTop) return;
            const current = stack.at(-1);
            const fallbackId = node.dataset.nutriumReturnFocus;
            void tick().then(() => {
                if (stack.at(-1) !== current) return;
                const opener = returnTo.find(control => isAvailable(control) && (!current || current.node.contains(control)));
                const fallback = !current && fallbackId
                    ? document.querySelector<HTMLElement>('[data-nutrium-focus="'+CSS.escape(fallbackId)+'"]')
                    : null;
                (opener ?? current?.node ?? fallback)?.focus({preventScroll: true});
            });
        },
    };
}
