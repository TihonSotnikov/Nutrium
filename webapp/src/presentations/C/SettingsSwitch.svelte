<script lang="ts">
    import SwitchControl from '../../runtime/SwitchControl.svelte';
    import Icon from './Icon.svelte';
    export let label:string;
    export let checked:boolean;
    export let disabled=false;
    export let icon='';
    export let change:(value:boolean)=>void;
</script>
<label class="settings-row settings-switch-row">
    {#if icon==='weight'}<span class="settings-icon" data-icon="weight"><Icon name="weight" size={19}/></span>{/if}
    <span class="settings-label">{label}</span>
    <SwitchControl {label} {checked} {disabled} {change}/>
</label>
