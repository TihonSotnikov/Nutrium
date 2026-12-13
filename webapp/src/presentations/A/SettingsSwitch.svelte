<script lang="ts">
    import SwitchControl from '../../runtime/SwitchControl.svelte';
    export let label: string;
    export let checked: boolean;
    export let disabled = false;
    export let icon = '';
    export let change: (value: boolean) => void;
</script>

<label class="settings-row settings-switch-row">
    {#if icon === 'weight'}<svg
            class="settings-icon"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="1.85"
            stroke-linecap="round"
            stroke-linejoin="round"
            aria-hidden="true"><path d="M5 4h14l2 5-2 12H5L3 9z M8 10a4 4 0 0 1 8 0 M12 10l2-2" /></svg
        >{/if}
    <span class="settings-label">{label}</span>
    <SwitchControl {label} {checked} {disabled} {change}/>
</label>
