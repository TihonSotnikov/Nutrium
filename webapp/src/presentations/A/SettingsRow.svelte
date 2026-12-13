<script lang="ts">
    export let label: string;
    export let value = '';
    export let detail = '';
    export let icon = '';
    export let action: (() => void) | undefined = undefined;
    export let disabled = false;
    export let danger = false;
    export let accessibleLabel = '';
    export let indicator: 'chevron' | 'download' | 'none' = 'chevron';
    const descriptionId = 'setting-' + crypto.randomUUID();
    const paths: Record<string, string> = {
        user: 'M20 21v-2a7 7 0 0 0-7-7h-2a7 7 0 0 0-7 7v2 M12 3a4 4 0 1 0 0 8 4 4 0 1 0 0-8',
        target: 'M12 2a10 10 0 1 0 0 20 10 10 0 1 0 0-20 M12 7a5 5 0 1 0 0 10 5 5 0 1 0 0-10 M12 11v2',
        meal: 'M4 3v6a3 3 0 0 0 6 0V3 M7 3v18 M18 3c-3 3-4 6-4 9h4v9',
        saved: 'M6 3h12v18l-6-4-6 4z',
        clock: 'M12 2a10 10 0 1 0 0 20 10 10 0 1 0 0-20 M12 6v6l4 2',
        weight: 'M5 4h14l2 5-2 12H5L3 9z M8 10a4 4 0 0 1 8 0 M12 10l2-2',
        bell: 'M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9 M10 21h4',
        report: 'M5 3h14v18H5z M9 16v-3 M12 16V9 M15 16v-5',
        limits: 'M3 19a10 10 0 1 1 18 0 M12 14l5-5 M12 14h.1',
        privacy: 'M12 2l9 4v6c0 5-5 8-9 10-4-2-9-5-9-10V6z M8 12l3 3 5-6',
        about: 'M12 2a10 10 0 1 0 0 20 10 10 0 1 0 0-20 M12 11v6 M12 7h.1',
    };
</script>

{#snippet content()}
    {#if paths[icon]}<svg
            class="settings-icon"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="1.7"
            stroke-linecap="round"
            stroke-linejoin="round"
            aria-hidden="true"><path d={paths[icon]} /></svg
        >{/if}
    <span class="settings-label"
        >{label}{#if detail}<small id={descriptionId + '-detail'}>{detail}</small>{/if}</span
    >
    {#if value}<span class="settings-value" id={descriptionId + '-value'}>{value}</span>{/if}
{/snippet}
{#if action}
    <button
        type="button"
        class="settings-row"
        class:settings-danger={danger}
        aria-label={accessibleLabel || label}
        aria-describedby={[value ? descriptionId + '-value' : '', detail ? descriptionId + '-detail' : '']
            .filter(Boolean)
            .join(' ') || undefined}
        {disabled}
        on:click={action}
    >
        {@render content()}{#if indicator === 'chevron'}<svg
                class="settings-chevron"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                stroke-width="1.8"
                stroke-linecap="round"
                aria-hidden="true"><path d="m9 6 6 6-6 6" /></svg
            >{:else if indicator === 'download'}<svg
                class="settings-chevron"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                stroke-width="1.8"
                stroke-linecap="round"
                stroke-linejoin="round"
                aria-hidden="true"><path d="M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5" /></svg
            >{/if}
    </button>
{:else}
    <div class="settings-row">{@render content()}</div>
{/if}
