<script lang="ts">
    export let removable = false;
    export let allowButton = false;
    export let remove: ()=>void;
    import {createSwipe} from '../../motion/swipe';
    let offset=0;
    const {start,move,end,clicked,reset}=createSwipe({removable:()=>removable,allowButton:()=>allowButton,offset:value=>{offset=value;},remove:()=>remove()});
</script>
<!-- svelte-ignore a11y_click_events_have_key_events a11y_no_noninteractive_element_interactions (Capture only suppresses a trailing click after a swipe; child controls retain keyboard access.) -->
<div data-nutrium-swipe-removable={removable?'':undefined} class="swipe-card" class:removable class:dragging={offset!==0} on:click|capture={clicked} on:pointerdown={start} on:pointermove={move} on:pointerup={end} on:pointercancel={reset} on:lostpointercapture={reset} role="group" aria-label="Блюдо" style:transform={offset?'translateX('+offset+'px)':undefined}>
    <slot/>
</div>
<style>
    .swipe-card { touch-action: pan-y; transition: transform 165ms var(--ease); }
    .swipe-card.dragging { transition: none; }
    .swipe-card.removable { cursor: grab; }
</style>
