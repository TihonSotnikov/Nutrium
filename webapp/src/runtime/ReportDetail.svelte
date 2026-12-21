<script lang="ts">
    import {fullDate, nutritionDisplay} from './state';
    import type {Report} from './report';

    export let report: Report;
    const macros = [
        {key: 'protein', label: 'Белки'},
        {key: 'fat', label: 'Жиры'},
        {key: 'carbs', label: 'Углеводы'},
    ] as const;
    const weightNumber = new Intl.NumberFormat('ru', {minimumFractionDigits: 1, maximumFractionDigits: 1});
    const rangeDate = new Intl.DateTimeFormat('ru', {day: 'numeric', month: 'short', timeZone: 'UTC'});

    function title(value: Report['highlight']) {
        switch (value?.kind) {
            case 'goal_reached': return 'Средний вес достиг цели';
            case 'weight_progress': return 'Вы приблизились к цели по весу';
            case 'weight_steady': return 'Средний вес держится примерно на одном уровне';
            case 'protein_goal': return 'Цель по белку достигнута каждый день';
            case 'daily_entries': return 'Питание записано за каждый день';
            case 'first_report': return 'Ваш первый отчёт';
        }
    }

    function weightCoordinates(series: NonNullable<Report['weight_weeks']>) {
        const values = series.flatMap(([, value]) => value === null ? [] : [value]);
        if (values.length < 2) return [];
        const low = Math.min(...values);
        const high = Math.max(...values);
        const mid = (low + high) / 2;
        const span = Math.max(1, (high - low) * 1.25);
        return series.map(([date, value], index) => ({
            date, value, x: 8 + index * 304 / (series.length - 1),
            y: value === null ? null : 32 - (value - mid) * 54 / span,
        }));
    }

    $: highlight = report.highlight;
    $: curiosity = report.curiosity;
    $: nutrition = report.nutrition_summary;
    // Totals use every logged entry. Display daily comparisons only when their denominator is the full period.
    $: actual = nutrition?.paired_count === report.period ? nutrition?.actual : null;
    $: target = nutrition?.paired_count === report.period ? nutrition?.target : null;
    $: weight = report.weight_summary;
    $: measurements = report.weight;
    $: average = weight?.average;
    $: change = weight?.average_change;
    $: coordinates = weightCoordinates(report.weight_weeks ?? []);
    $: points = coordinates.filter(point => point.value !== null);
    $: lines = coordinates.flatMap((point, index) => {
        const previous = coordinates[index - 1];
        return previous && previous.y !== null && point.y !== null ? [{from: previous, to: point}] : [];
    });
</script>

<div class="stack report-detail">
    {#if report.sample}<p class="sample-note muted">Пример с вымышленными данными</p>{/if}
    {#if highlight}
        <section class="panel recap-highlight">
            <h2>{title(highlight)}</h2>
            {#if highlight.kind === 'weight_progress'}
                <p>На {weightNumber.format(highlight.change)} кг ближе по среднему весу.</p>
            {:else if highlight.kind === 'first_report'}
                <p>Записей о еде за этот период · {nutritionDisplay(highlight.count)}</p>
            {/if}
        </section>
    {/if}

    {#if report.recorded_total}
        <section class="panel recap-section">
            <h2>Питание</h2>
            <div class="summary"><strong>{nutritionDisplay(report.recorded_total.kcal)}</strong> ккал</div>
            <small>Записано {report.period === 7 ? 'за неделю' : 'за период'}</small>
            {#if actual && target}
                <p class="daily muted">{nutritionDisplay(actual.kcal)} из {nutritionDisplay(target.kcal)} ккал в день в среднем</p>
            {/if}
            <dl class="macro-grid">
                {#each macros as {key, label}}
                    <div class="macro-value">
                        <dt>{label}</dt>
                        <dd><strong>{nutritionDisplay(report.recorded_total[key])}</strong> г</dd>
                        {#if actual && target && target[key] > 0 && !(key === 'protein' && highlight?.kind === 'protein_goal')}
                            <dd class="muted macro-daily">{nutritionDisplay(actual[key])} / {nutritionDisplay(target[key])} г/день</dd>
                        {/if}
                    </div>
                {/each}
            </dl>
        </section>
    {/if}

    {#if measurements.length}
        <section class="panel recap-section">
            <h2>Вес</h2>
            {#if measurements.length >= 3 && average != null}
                <div class="summary"><strong>{weightNumber.format(average)}</strong> кг</div>
                <small>Средний вес {report.period === 7 ? 'за неделю' : 'за период'}</small>
                {#if change != null && Math.abs(change) >= 0.05 && !highlight?.kind.startsWith('weight_') && highlight?.kind !== 'goal_reached'}
                    <p class="daily muted">{change > 0 ? '+' : '−'}{weightNumber.format(Math.abs(change))} кг к предыдущему периоду</p>
                {/if}
            {:else}
                <div class="summary"><strong>{weightNumber.format(measurements[measurements.length - 1][1])}</strong> кг</div>
                <small>Последнее взвешивание · {fullDate(measurements[measurements.length - 1][0])}</small>
            {/if}
            {#if points.length >= 2}
                <svg class="report-weight-plot" viewBox="0 0 320 64" role="img"
                    aria-label={'Средний вес по неделям. ' + points.map(point => fullDate(point.date) + ' — ' + weightNumber.format(point.value!) + ' кг').join(', ')}>
                    <path d="M8 16H312 M8 32H312 M8 48H312" class="plot-grid" />
                    {#each lines as {from, to}}
                        <line x1={from.x} x2={to.x} y1={from.y} y2={to.y} />
                    {/each}
                    {#each points as point}
                        <circle cx={point.x} cy={point.y} r="3" />
                    {/each}
                </svg>
                <div class="plot-dates muted">
                    <span>{rangeDate.format(new Date(points[0].date))}</span>
                    <span>Средние по неделям</span>
                    <span>{rangeDate.format(new Date(points[points.length - 1].date))}</span>
                </div>
            {/if}
        </section>
    {/if}

    {#if curiosity}
        <section class="panel recap-fact">
            <h2>Любопытный факт</h2>
            {#if curiosity.kind === 'frequent'}
                <p>Чаще всего в дневнике встречается «{curiosity.food}» · {curiosity.count} записи</p>
            {:else if curiosity.kind === 'protein'}
                <p>На «{curiosity.food}» пришлось {curiosity.share}% записанного белка.</p>
            {:else if curiosity.kind === 'kcal'}
                <p>На «{curiosity.food}» пришлось {curiosity.share}% записанных калорий.</p>
            {:else if curiosity.kind === 'variety'}
                <p>В дневнике за этот период · {curiosity.count} разных названий блюд.</p>
            {/if}
        </section>
    {/if}
</div>

<style>
    .report-detail { gap: 12px; }
    .report-detail .panel { margin: 0; padding: 16px; }
    .report-detail h2 { font-size: 15px; line-height: 1.25; margin: 0 0 8px; }
    .report-detail p { margin: 0; }
    .report-detail .recap-highlight, .report-detail .recap-fact {
        background: var(--accent-light, var(--panel));
    }
    .report-detail .recap-highlight h2 { font-size: 22px; margin-bottom: 0; }
    .recap-highlight h2 + p { margin-top: 6px; }
    .recap-fact p { overflow-wrap: anywhere; }
    .summary { line-height: 1.15; font-variant-numeric: tabular-nums; }
    .summary strong { font-size: clamp(29px, 8vw, 39px); letter-spacing: -.035em; }
    .report-detail .daily { font-size: 13px; margin-top: 5px; }
    .macro-grid {
        display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px;
        margin: 12px 0 0; padding-top: 10px; border-top: 1px solid var(--line, currentColor);
    }
    dt { font-size: 12px; }
    dd { margin: 0; font-variant-numeric: tabular-nums; }
    .macro-daily { font-size: 11px; }
    .report-weight-plot { display: block; width: 100%; max-height: 108px; margin-top: 8px; }
    .report-weight-plot line, .plot-grid { fill: none; stroke: currentColor; stroke-width: 1.6; }
    .plot-grid { opacity: .14; }
    circle { fill: currentColor; }
    .plot-dates { display: flex; justify-content: space-between; gap: 5px; font-size: 11px; }
    .sample-note { font-size: 13px; }
</style>
