<script lang="ts">
    import {metrics} from '../../runtime/copy';
    import {displayProgress} from '../../runtime/diary-model';
    import {nutritionDisplay, round, type Diary} from '../../runtime/state';
    import Icon from './Icon.svelte';

    export let day: Diary;
    export let canWeigh: boolean;
    export let busy: boolean;
    export let openWeight: () => void;

    $: measurement = day.entries.find(entry => entry.kind === 'weight');
    $: balance = day.total && displayProgress(day.total.kcal, day.target?.kcal);

    // Both strokes follow the same twelve soft waves, starting at twelve o'clock.
    const point = (step:number, radius:number) => {
        const angle = step * Math.PI / 12;
        return (64 + radius * Math.sin(angle)) + ' ' + (64 - radius * Math.cos(angle));
    };
    const dial = 'M' + point(0, 52) + Array.from({length:24}, (_,i) =>
        'Q' + point(i+.5, i%2 ? 47 : 58) + ' ' + point(i+1, 52)
    ).join('') + 'Z';
</script>

{#if day.total}
    <section class="day-energy" class:over={balance?.over} aria-label="Калории за день">
        <div class="energy-reading">
            <h2>Калории</h2>
            <strong class="energy-total" class:long={day.total.kcal>=9999.5}>{nutritionDisplay(day.total.kcal)}</strong>
            <span class="energy-target">{balance ? 'из ' + nutritionDisplay(day.target?.kcal) + ' ккал' : 'ккал'}</span>
        </div>
        {#if balance}
            <div class="energy-dial" aria-hidden="true">
                <svg class="dial-face" viewBox="0 0 128 128">
                    <path class="dial-track" d={dial}/>
                    <path class="dial-progress" d={dial} pathLength="100" stroke-dasharray="100 100"
                        style:stroke-dashoffset={100 * (1 - balance.fraction)}
                        class:empty={!balance.fraction}/>
                </svg>
                <span class:compact={balance.percentLabel.length>3}>{balance.percentLabel}<small>%</small></span>
            </div>
            <div class="energy-balance">
                {balance.label}
                {#if balance.difference}<b>{nutritionDisplay(balance.difference)} ккал</b>{/if}
            </div>
        {/if}
    </section>
    <div class="day-macros" aria-label="Белки, жиры и углеводы">
        {#each metrics.slice(1) as [key, label, unit] (key)}
            {@const progress = displayProgress(day.total[key], day.target?.[key])}
            <div class="macro-tile" data-metric={key}>
                <span class="macro-label">{label}</span>
                <strong>{nutritionDisplay(day.total[key])}{#if !day.target} <small>{unit}</small>{/if}</strong>
                {#if day.target}<small>{progress ? 'из' : 'Цель'} {nutritionDisplay(day.target[key])} {unit}</small>{/if}
                {#if progress}
                    <div class="progress" class:over-target={progress.over} aria-hidden="true"><span style:--progress={progress.fraction}></span></div>
                {/if}
            </div>
        {/each}
    </div>
{:else}
    <div class="panel nutrition-unavailable"><Icon name="plate"/> <p>Без расчёта КБЖУ</p></div>
{/if}
{#if canWeigh}
    <button class="day-weight" aria-label={measurement ? 'Изменить вес' : 'Записать вес'} disabled={busy} on:click={openWeight}>
        <span class="weight-symbol"><Icon name="scale" size={21}/></span>
        <span class="grow">Вес</span>
        {#if measurement}<strong>{round(measurement.data.value)} <small>кг</small></strong>
        {:else}<small>Нет записи</small>{/if}
        <Icon name={measurement ? 'edit' : 'add'} size={18}/>
    </button>
{/if}
