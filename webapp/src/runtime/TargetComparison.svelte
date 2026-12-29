<script lang="ts">
    import {metrics} from './copy';
    import {nutritionDisplay, type Nutrition} from './state';

    export let current: Nutrition;
    export let proposed: Nutrition;
</script>

<table class="proposal-comparison" aria-label="Сравнение целей питания">
    <thead>
        <tr>
            <th scope="col">Цель</th>
            <th scope="col">Сейчас</th>
            <th scope="col">Будет</th>
        </tr>
    </thead>
    <tbody>
        {#each metrics as [key, label, unit]}
            <tr>
                <th scope="row">{label}, {unit}</th>
                <td>{nutritionDisplay(current[key])}</td>
                <td><strong>{nutritionDisplay(proposed[key])}</strong></td>
            </tr>
        {/each}
    </tbody>
</table>

<style>
    /* Reserve the two numeric columns before wrapping the metric and its unit. */
    th:not(:first-child), td { white-space: nowrap; }
</style>
