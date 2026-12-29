<script lang="ts">
    import { displayProgress } from '../../runtime/diary-model';
    export let value: number;
    export let target: number;
    $: progress = displayProgress(value, target);
</script>

{#if progress}
    <div class="meter" class:over-target={progress.over} aria-hidden="true">
        <span style:transform={'scaleX(' + progress.fraction + ')'}></span>
    </div>
{/if}
