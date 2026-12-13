<script lang="ts">
    export let label:string;
    export let checked:boolean;
    export let disabled=false;
    export let change:(value:boolean)=>void;
</script>

<span class="settings-switch-control">
    <input class="settings-switch" type="checkbox" role="switch" aria-label={label}
        {checked} {disabled} on:change={e=>{
            const next=e.currentTarget.checked;
            e.currentTarget.checked=checked;
            change(next);
        }}/>
    <span class="settings-switch-track" aria-hidden="true"><span class="settings-switch-thumb"></span></span>
</span>
