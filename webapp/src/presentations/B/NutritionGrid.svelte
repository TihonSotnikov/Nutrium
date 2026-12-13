<script lang="ts">
    import {metrics} from '../../runtime/copy';

    export let value:(key:typeof metrics[number][0])=>string|number;
</script>

<dl class="nutrition-grid">
    {#each metrics as [key,label,unit]}
        <div>
            <dt>{key==='kcal'?'Калории':label}</dt>
            <dd><strong>{value(key)}</strong> <span>{unit}</span></dd>
        </div>
    {/each}
</dl>
