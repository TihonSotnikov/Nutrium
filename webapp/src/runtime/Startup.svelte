<script lang="ts">
    import {fade} from 'svelte/transition';
    import {reducedMotion} from '../motion/foundation';
    import BrandLogo from './BrandLogo.svelte';
    export let loading:boolean;
    export let error:string;
    export let retry:()=>void;
</script>

<div class="nutrium-startup" aria-busy={loading} out:fade|global={{duration:reducedMotion()?0:180}}>
    <BrandLogo size={72}/>
    <h1>Nutrium</h1>
    {#if loading}
        <div class="startup-indicator" role="status" aria-label="Загрузка"></div>
    {:else}
        <p role="alert">{error}</p>
        <button on:click={retry}>Повторить</button>
    {/if}
</div>
