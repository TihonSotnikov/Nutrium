import {tick} from 'svelte';

const candidates = 'button:not(:disabled), input:not(:disabled):not([type=hidden]), textarea:not(:disabled), select:not(:disabled), a[href], [tabindex]:not([tabindex="-1"])';

export function createDialogFocus(back:()=>void) {
    type Layer = {node:HTMLElement; host:HTMLElement; previous:HTMLElement|null; lastFocused?:HTMLElement};
    const layers:Layer[] = [];
    const top = () => layers.at(-1);
    let rootTrigger:HTMLElement|null=null;

    function sync() {
        for (const [index, layer] of layers.entries()) {
            layer.host.inert = layer !== top();
            layer.host.style.setProperty('--dialog-depth',String(index));
        }
    }

    function focus(node:HTMLElement|null|undefined) {
        if (!node?.isConnected || node.closest('[inert],[hidden],:disabled') || !node.getClientRects().length) return false;
        node.focus({preventScroll:true});
        return document.activeElement===node;
    }

    function rememberTrigger(event:Event) {
        if (!(event.target instanceof Element)) return;
        // A pointer activation can open a sheet without focusing its trigger in WebKit.
        const node=event.type==='click'
            ? event.target.closest<HTMLElement>('button,input,textarea,select,summary,a[href]')
            : event.target;
        if (!(node instanceof HTMLElement)) return;
        const layer=top();
        if (layer && node!==layer.node && layer.node.contains(node)) layer.lastFocused=node;
        if (!layer && node.closest('main,nav')) rootTrigger=node;
    }

    function dialogFocus(node:HTMLElement) {
        const parent=top();
        const active=document.activeElement;
        const previous=parent?.lastFocused ?? rootTrigger
            ?? (active instanceof HTMLElement&&active!==document.body?active:null);
        const layer:Layer={node,host:node.closest<HTMLElement>('.overlay,.capture-overlay')??node,previous};
        layers.push(layer);
        node.tabIndex=-1;
        sync();
        void tick().then(() => {
            if (top()===layer && !node.contains(document.activeElement)) focus(node);
        });

        function keydown(event:KeyboardEvent) {
            if (top()!==layer || event.defaultPrevented) return;
            if (event.key==='Escape') {
                event.preventDefault();
                back();
            } else if (event.key==='Tab') {
                const controls=Array.from(node.querySelectorAll<HTMLElement>(candidates)).filter(
                    control => !control.closest('[hidden],[inert]') && control.getClientRects().length>0
                );
                const index=controls.indexOf(document.activeElement as HTMLElement);
                const next=index+(event.shiftKey?-1:1);
                if (index===-1 || next<0 || next>=controls.length) {
                    event.preventDefault();
                    focus(event.shiftKey?controls.at(-1):controls[0]) || focus(node);
                }
            }
        }

        document.addEventListener('keydown',keydown);
        return {destroy() {
            const wasTop=top()===layer;
            layers.splice(layers.indexOf(layer),1);
            document.removeEventListener('keydown',keydown);
            sync();
            if (!wasTop) return;
            const parent=top();
            void tick().then(() => {
                if (top()!==parent) return;
                const previous=layer.previous;
                if ((!parent || parent.node.contains(previous)) && focus(previous)) return;
                if (parent) {
                    focus(parent.lastFocused) || focus(parent.node);
                } else if (!focus(rootTrigger) && node.dataset.nutriumSurface==='capture') {
                    focus(document.querySelector<HTMLElement>('[data-nutrium-focus="capture.open"]'));
                }
            });
        }};
    }
    return {dialogFocus,rememberTrigger};
}
