<script lang="ts">
    import {createSwipe} from '../../motion/swipe';
    import Icon from './Icon.svelte';
    export let removable = false;
    export let remove: ()=>void;

    let offset=0;
    const {start,move,end,clicked,reset}=createSwipe({
        removable:()=>removable,
        allowButton:()=>false,
        offset:value=>{offset=value;},
        remove:()=>remove(),
    });
</script>

<div class="swipe-track" class:armed={Math.abs(offset)>72}>
    {#if removable}
        <span class="swipe-signal" class:from-right={offset<0} aria-hidden="true" style:opacity={Math.min(1,Math.abs(offset)/38)}>
            <Icon name="close" size={18}/>
        </span>
    {/if}
    <!-- svelte-ignore a11y_click_events_have_key_events a11y_no_noninteractive_element_interactions (Swipe supplements the explicit exclude button.) -->
    <div data-nutrium-swipe-removable={removable?'':undefined} class="swipe-card" class:removable class:dragging={offset!==0}
        on:click|capture={clicked} on:pointerdown={start} on:pointermove={move} on:pointerup={end}
        on:pointercancel={reset} on:lostpointercapture={reset} role="group" aria-label="Блюдо" style:translate={offset+'px 0'}>
        <slot/>
    </div>
</div>

<style>
    .swipe-track {position:relative; overflow:hidden; isolation:isolate}
    .swipe-card {touch-action:pan-y; transition:translate .24s var(--ease)}
    .swipe-card.removable {cursor:grab}
    .swipe-card.dragging {cursor:grabbing; transition:none}
    .swipe-signal {position:absolute; inset:0; display:flex; align-items:center; padding-inline:13px; background:var(--danger-paper); color:var(--danger)}
    .swipe-signal.from-right {justify-content:flex-end}
    .armed .swipe-signal {background:var(--danger); color:var(--panel)}
</style>
