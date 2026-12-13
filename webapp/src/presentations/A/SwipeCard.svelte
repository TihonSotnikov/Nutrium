<script lang="ts">
    export let removable = false;
    export let allowButton = false;
    export let remove: () => void;
    import { createSwipe } from '../../motion/swipe';
    let offset = 0;
    let tracking = false;
    const { start, move, end, clicked, reset } = createSwipe({
        removable: () => removable,
        allowButton: () => allowButton,
        offset: (value) => {
            tracking = value !== 0;
            offset = value;
        },
        remove: () => remove(),
    });
</script>

<!-- svelte-ignore a11y_click_events_have_key_events a11y_no_noninteractive_element_interactions (Capture only suppresses a trailing click after a swipe; child controls retain keyboard access.) -->
<div
    data-nutrium-swipe-removable={removable ? '' : undefined}
    class="swipe-card"
    class:removable
    class:tracking
    on:click|capture={clicked}
    on:pointerdown={start}
    on:pointermove={move}
    on:pointerup={end}
    on:pointercancel={reset}
    on:lostpointercapture={reset}
    role="group"
    aria-label="Блюдо"
    style:transform={'translateX(' + offset + 'px)'}
>
    <slot />
</div>

<style>
    .swipe-card {
        touch-action: pan-y;
        transition: transform 205ms var(--snap);
    }
    .swipe-card.tracking {
        transition: none;
    }
    .swipe-card.removable {
        cursor: grab;
    }
</style>
