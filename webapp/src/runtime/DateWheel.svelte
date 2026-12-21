<script lang="ts">
    import {onDestroy} from 'svelte';
    import {reducedMotion} from '../motion/foundation';

    export let label: string;
    export let value: number;
    export let min: number;
    export let max: number;
    export let format: (value: number) => string = String;
    export let change: (value: number) => void;

    const rowHeight = 44;
    const rows = [-3, -2, -1, 0, 1, 2, 3];
    let offset = 0;
    let frame = 0;
    let scrollTimer: ReturnType<typeof setTimeout>;
    let drag: {id: number; start: number; y: number; time: number; velocity: number} | null = null;
    onDestroy(stop);

    function stop() {
        cancelAnimationFrame(frame);
        clearTimeout(scrollTimer);
    }

    function select(next: number) {
        const selected = Math.min(max, Math.max(min, next));
        if (selected !== value) {
            value = selected;
            change(selected);
        }
    }

    function move(delta: number) {
        const position = offset + delta;
        const steps = Math.round(-position / rowHeight);
        select(value + steps);
        offset = position + steps * rowHeight;
        if ((value === min && offset > 0) || (value === max && offset < 0)) offset = 0;
    }

    function settle(velocity = 0) {
        stop();
        if (reducedMotion()) {
            offset = 0;
            return;
        }
        function advance() {
            if (Math.abs(velocity) > 1) {
                move(velocity);
                velocity *= 0.84;
            } else {
                offset *= 0.65;
            }
            if (Math.abs(offset) > 0.3 || Math.abs(velocity) > 1) frame = requestAnimationFrame(advance);
            else offset = 0;
        }
        advance();
    }

    function start(event: PointerEvent & {currentTarget: HTMLElement}) {
        if (!event.isPrimary || event.button !== 0) return;
        stop();
        event.currentTarget.setPointerCapture(event.pointerId);
        drag = {id: event.pointerId, start: event.clientY, y: event.clientY, time: event.timeStamp, velocity: 0};
    }

    function track(event: PointerEvent) {
        if (drag?.id !== event.pointerId) return;
        const delta = event.clientY - drag.y;
        drag.velocity = 0.55 * drag.velocity + 0.45 * delta * 16 / Math.max(8, event.timeStamp - drag.time);
        move(delta);
        drag.y = event.clientY;
        drag.time = event.timeStamp;
    }

    function finish(event: PointerEvent & {currentTarget: HTMLElement}) {
        if (drag?.id !== event.pointerId) return;
        const last = drag;
        drag = null;
        if (event.type !== 'pointerup') {
            settle();
            return;
        }
        if (Math.abs(event.clientY - last.start) < 5) {
            const rect = event.currentTarget.getBoundingClientRect();
            select(value + Math.round((event.clientY - rect.top - rect.height / 2) / rowHeight));
            settle();
        } else {
            settle(event.timeStamp - last.time > 90 ? 0 : Math.min(50, Math.max(-50, last.velocity)));
        }
    }

    function wheel(event: WheelEvent) {
        stop();
        const delta = event.deltaY * (event.deltaMode ? 16 : 1);
        move(-Math.sign(delta) * Math.min(rowHeight, Math.abs(delta)));
        scrollTimer = setTimeout(settle, 80);
    }

    function keydown(event: KeyboardEvent) {
        const next = {
            ArrowUp: value + 1,
            ArrowDown: value - 1,
            PageUp: value + 10,
            PageDown: value - 10,
            Home: min,
            End: max,
        }[event.key];
        if (next === undefined) return;
        event.preventDefault();
        stop();
        offset = 0;
        select(next);
    }
</script>

<div
    class="date-wheel"
    role="spinbutton"
    tabindex="0"
    aria-label={label}
    aria-valuemin={min}
    aria-valuemax={max}
    aria-valuenow={value}
    aria-valuetext={format(value)}
    style:--date-row="{rowHeight}px"
    on:pointerdown={start}
    on:pointermove={track}
    on:pointerup={finish}
    on:pointercancel={finish}
    on:lostpointercapture={finish}
    on:wheel|nonpassive|preventDefault={wheel}
    on:keydown={keydown}
>
    {#each rows as row}
        {@const item = value + row}
        {@const distance = Math.abs(row + offset / rowHeight)}
        {#if item >= min && item <= max}
            <span
                aria-hidden="true"
                class:selected={row === 0}
                style:transform="translateY(calc(-50% + {row * rowHeight + offset}px)) scale({1 - distance * 0.055})"
                style:opacity={Math.max(0.25, 1 - distance * 0.29)}
            >{format(item)}</span>
        {/if}
    {/each}
</div>

<style>
    .date-wheel {
        position: relative; height: calc(var(--date-row) * 5); overflow: hidden;
        touch-action: none; user-select: none; -webkit-user-select: none; cursor: grab;
        border-radius: 6px; outline-offset: -2px;
    }
    .date-wheel:active { cursor: grabbing; }
    .date-wheel span {
        position: absolute; inset: 50% 0 auto; display: grid; place-items: center;
        pointer-events: none; font-size: clamp(1rem, 5vw, 1.25rem); white-space: nowrap;
    }
    .date-wheel .selected { font-weight: 720; }
</style>
