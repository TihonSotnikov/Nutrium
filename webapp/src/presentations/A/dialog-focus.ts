import { tick } from 'svelte';

const controls =
    'button, input, textarea, select, a[href], summary, [tabindex]';
const surfaces: HTMLElement[] = [];

type DialogOptions = { back: () => void; returnTo?: () => HTMLElement | undefined };

export function dialogFocus(node: HTMLElement, options: DialogOptions | (() => void)) {
    const { back, returnTo } = typeof options === 'function' ? { back: options } : options;
    const previous = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    node.tabIndex = -1;
    surfaces.push(node);
    const top = () => surfaces.at(-1);
    const sync = () => {
        for (const surface of surfaces) {
            const active = surface === top();
            surface.inert = !active;
            surface.toggleAttribute('data-a-modal-top', active);
        }
    };
    sync();

    void tick().then(() => {
        if (top() === node && !node.contains(document.activeElement)) node.focus({ preventScroll: true });
    });

    function keydown(event: KeyboardEvent) {
        if (top() !== node) return;
        if (event.key === 'Escape' && !event.defaultPrevented) {
            event.preventDefault();
            back();
        }
        if (event.key !== 'Tab') return;
        const tabbable = [...node.querySelectorAll<HTMLElement>(controls)].filter(
            (control) =>
                control.tabIndex >= 0 &&
                !control.matches(':disabled') &&
                !control.closest('[inert]') &&
                control.getClientRects().length > 0 &&
                getComputedStyle(control).visibility === 'visible',
        );
        const first = tabbable[0];
        const last = tabbable.at(-1);
        const active = document.activeElement;
        if (!first || !last) {
            event.preventDefault();
        } else if (
            active === node ||
            !tabbable.includes(active as HTMLElement) ||
            (event.shiftKey ? active === first : active === last)
        ) {
            event.preventDefault();
            (event.shiftKey ? last : first).focus();
        }
    }
    node.addEventListener('keydown', keydown);

    return {
        destroy() {
            const wasTop = top() === node;
            surfaces.splice(surfaces.indexOf(node), 1);
            node.removeEventListener('keydown', keydown);
            sync();
            if (!wasTop) return;
            void tick().then(() => {
                if (node.isConnected) return;
                const current = top();
                if (current?.contains(document.activeElement)) return;
                const restore = [previous, returnTo?.()].find(
                    (element) =>
                        element?.isConnected &&
                        element !== document.body &&
                        element !== document.documentElement &&
                        !element.matches(':disabled') &&
                        !element.closest('[inert]') &&
                        (!current || current.contains(element)),
                );
                (restore ?? current)?.focus({ preventScroll: true });
            });
        },
    };
}
