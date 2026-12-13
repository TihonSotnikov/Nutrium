<script lang="ts">
    export let removable = false;
    export let allowButton = false;
    export let remove: ()=>void;
    import {createSwipe} from '../../motion/swipe';
    import Icon from './Icon.svelte';
    let offset=0;
    const {start,move,end,clicked,reset}=createSwipe({removable:()=>removable,allowButton:()=>allowButton,offset:value=>{offset=value;},remove:()=>remove()});
</script>
<!-- svelte-ignore a11y_click_events_have_key_events a11y_no_noninteractive_element_interactions (Capture only suppresses a trailing click after a swipe; child controls retain keyboard access.) -->
<div data-nutrium-swipe-removable={removable?'':undefined} class="swipe-card" class:removable class:dragging={offset!==0}
    class:from-right={offset<0} on:click|capture={clicked} on:pointerdown={start} on:pointermove={move} on:pointerup={end}
    on:pointercancel={reset} on:lostpointercapture={reset} role="group" aria-label="Блюдо" style:--drag={offset+'px'}>
    {#if removable}<span class="swipe-reveal" aria-hidden="true"><Icon name="close" size={19}/></span>{/if}
    <div class="swipe-surface"><slot/></div>
</div>
<style>
    .swipe-card { position: relative; touch-action: pan-y; }
    .swipe-card.dragging { overflow: clip; border-radius: 26px; }
    .swipe-card.removable { cursor: grab; }
    .swipe-card.dragging { cursor: grabbing; }
    .swipe-surface { position: relative; transform: translateX(var(--drag)); transition: transform 170ms var(--settle); }
    .dragging .swipe-surface { transition: none; }
    .swipe-reveal { position: absolute; inset: 0; display: grid; justify-items: start; align-items: center; padding-inline: 16px; border-radius: 26px; opacity: 0; color: var(--danger); background: var(--danger-light); pointer-events: none; }
    .dragging .swipe-reveal { opacity: 1; }
    .from-right .swipe-reveal { justify-items: end; }
</style>
