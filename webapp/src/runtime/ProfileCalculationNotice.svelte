<script lang="ts">
    import type {ProfilePreview} from './state';
    export let preview:ProfilePreview|undefined;
</script>
{#if preview}
    <p class="notice">{preview.reason || 'Не удалось рассчитать цели питания. Проверьте данные.'}</p>
{/if}
