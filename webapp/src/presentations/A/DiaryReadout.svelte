<script lang="ts">
    import { metrics } from '../../runtime/copy';
    import { displayProgress } from '../../runtime/diary-model';
    import { nutritionDisplay, round, type Diary } from '../../runtime/state';
    import Icon from './Icon.svelte';
    import Meter from './Meter.svelte';

    export let day: Diary;
    export let canWeigh: boolean;
    export let openWeight: () => void;

    $: measurement = day.entries.find((entry) => entry.kind === 'weight');
    $: balance = day.total && displayProgress(day.total.kcal, day.target?.kcal);
</script>

<section class="day-ledger" aria-label="Итоги дня">
    <div class="energy-ticket">
        {#if day.total}
            <h2>Калории</h2>
            <div class="energy-number">
                <strong>{nutritionDisplay(day.total.kcal)}</strong>
                <span>{balance ? 'из ' + nutritionDisplay(day.target?.kcal) + ' ' : ''}ккал</span>
            </div>
            {#if day.target && balance}
                <Meter value={day.total.kcal} target={day.target.kcal} />
                <div class="energy-balance" class:over-target={balance.over}>
                    <span>{balance.label}</span>
                    {#if balance.difference}<strong>{nutritionDisplay(balance.difference)} ккал</strong>{/if}
                </div>
            {/if}
        {:else}
            <h2>Без расчёта КБЖУ</h2>
        {/if}
    </div>

    {#if day.total || canWeigh}
        <div class="ledger-metrics" class:with-weight={canWeigh}>
            {#if day.total}
                {#each metrics.slice(1) as [key, label, unit]}
                    <div class="ledger-cell" data-metric={key}>
                        <span class="ledger-label">{label}</span>
                        <strong>{nutritionDisplay(day.total[key])}{#if !day.target} <small>{unit}</small>{/if}</strong>
                        {#if day.target}
                            <small>{day.target[key] ? 'из' : 'Цель'} {nutritionDisplay(day.target[key])} {unit}</small>
                            <Meter value={day.total[key]} target={day.target[key]} />
                        {/if}
                    </div>
                {/each}
            {/if}
            {#if canWeigh}
                <button
                    class="ledger-cell weight-cell"
                    class:weight-only={!day.total}
                    data-metric="weight"
                    data-nutrium-focus="diary.weight"
                    aria-label={measurement ? 'Изменить вес' : 'Записать вес'}
                    aria-describedby="a-diary-weight-value"
                    on:click={openWeight}
                >
                    <span class="ledger-label">Вес <Icon name="edit" size={14} /></span>
                    {#if measurement}
                        <strong id="a-diary-weight-value">{round(measurement.data.value)} <small>кг</small></strong>
                    {:else}
                        <strong aria-hidden="true">—</strong><small id="a-diary-weight-value">Нет записи</small>
                    {/if}
                </button>
            {/if}
        </div>
    {/if}
</section>
