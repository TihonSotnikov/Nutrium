<script lang="ts">
    import type {ProfilePreview} from './state';
    export let preview:ProfilePreview|undefined;
    // Previously saved previews have only the text reason.
    $: tracker = preview?.reason_code === 'tracker' ||
        preview?.reason === 'Подбор целей пока недоступен. Дневником можно пользоваться без персонализации.';
</script>
{#if preview && !tracker}
    <p class="notice">{preview.reason || 'Не удалось рассчитать дневные цели. Проверьте данные.'}</p>
{/if}
