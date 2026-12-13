<script lang="ts">
    import {metrics} from '../../runtime/copy';
    import {nutritionDisplay, round, type Diary} from '../../runtime/state';
    import Icon from './Icon.svelte';

    export let day: Diary;
    export let canWeigh: boolean;
    export let busy: boolean;
    export let openWeight: () => void;

    $: measurement = day.entries.find(entry => entry.kind === 'weight');
    $: remaining = day.target && day.total ? day.target.kcal - day.total.kcal : null;
    const fraction = (actual: number, target: number) => target > 0
        ? Math.min(1, Math.max(0, actual / target)) : 0;
</script>

{#if day.total}
    <section class="day-energy" aria-label="Калории за день">
        <div class="energy-reading">
            <h2>Калории</h2>
            <strong class="energy-total">{nutritionDisplay(day.total.kcal)}</strong>
            <span class="energy-target">{day.target ? 'из ' + nutritionDisplay(day.target.kcal) + ' ккал' : 'ккал'}</span>
            {#if remaining !== null}
                <span class="energy-balance" class:over={remaining < 0}>
                    {#if remaining === 0}Цель достигнута
                    {:else}{remaining < 0 ? 'Сверх цели' : 'Осталось'} <b>{nutritionDisplay(Math.abs(remaining))} ккал</b>{/if}
                </span>
            {/if}
        </div>
        {#if day.target && day.target.kcal > 0}
            <div class="energy-dial" class:over={remaining !== null && remaining < 0} aria-hidden="true">
                <svg class="dial-face" viewBox="0 0 128 128">
                    <circle class="dial-track" cx="64" cy="64" r="52"/>
                    <circle class="dial-ticks" cx="64" cy="64" r="39" pathLength="48"/>
                    <circle class="dial-progress" cx="64" cy="64" r="52" pathLength="1"
                        style:stroke-dashoffset={1 - fraction(day.total.kcal, day.target.kcal)}
                        class:empty={day.total.kcal <= 0}/>
                </svg>
                <span><Icon name="plate" size={40}/></span>
            </div>
        {/if}
    </section>
    <div class="day-macros" aria-label="Белки, жиры и углеводы">
        {#each metrics.slice(1) as [key, label, unit] (key)}
            <div class="macro-tile" data-metric={key}>
                <span class="macro-label">{label}</span>
                <strong>{nutritionDisplay(day.total[key])}</strong>
                <small>{day.target ? 'из ' + nutritionDisplay(day.target[key]) + ' ' + unit : unit}</small>
                {#if day.target && day.target[key] > 0}
                    <div class="progress" aria-hidden="true"><span style:--progress={fraction(day.total[key], day.target[key])}></span></div>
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
