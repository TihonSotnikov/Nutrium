<script lang="ts">
    import { metrics } from '../../runtime/copy';
    import { fullDate, nutritionDisplay, round, type Nutrition } from '../../runtime/state';
    export let report: any;
    import { axisScale } from '../../runtime/history-model';
    $: nutrition = report.nutrition_summary as
        | {
              complete_count: number;
              paired_count: number;
              complete_average: Nutrition | null;
              actual: Nutrition | null;
              target: Nutrition | null;
          }
        | undefined;
    $: weight = report.weight_summary as
        | {
              count: number;
              average: number | null;
              change: number | null;
              previous_count: number;
              previous_average: number | null;
              average_change: number | null;
          }
        | undefined;
    $: observations = (report.weight_chart ||
        report.weight?.map(([date, value]: [string, number]) => [date, value, null]) ||
        []) as [string, number | null, number | null][];
    $: values = observations.flatMap(([, value]) => (value === null ? [] : [value]));
    const dayMs = 86400000;
    const day = (date: string) => Date.parse(date + 'T00:00:00Z') / dayMs;
    $: first = day(report.start);
    $: last = day(report.end);
    $: span = Math.max(1, last - first);
    $: scale = axisScale(values, 'weight');
    const x = (date: number, start: number, width: number) => 36 + (248 * (date - start)) / width;
    const y = (value: number, min: number, max: number) => 140 - (118 * (value - min)) / (max - min);
    $: dots = observations
        .flatMap(([date, value]) =>
            value === null
                ? []
                : [{ date, value, x: x(day(date), first, span), y: y(value, scale.low, scale.high) }],
        )
        .sort((a, b) => a.x - b.x);
    $: dates = Array.from(
        { length: Math.min(7, span + 1) },
        (_, i) => first + Math.round((i * span) / Math.max(1, Math.min(6, span))),
    );
    const dateLabel = (n: number) =>
        new Date(n * dayMs).toISOString().slice(5, 10).split('-').reverse().join('.');
    const signed = (v: number) => `${v > 0 ? '+' : ''}${round(v)}`;
    function nutritionConclusion(actual: Nutrition, target: Nutrition) {
        const diff = actual.kcal - target.kcal,
            protein = actual.protein - target.protein;
        const kcal =
            Math.abs(diff) < 0.5
                ? 'Среднее потребление калорий соответствует цели.'
                : `В среднем калорий на ${nutritionDisplay(Math.abs(diff))} ккал ${diff > 0 ? 'больше' : 'меньше'} дневной цели.`;
        const p =
            Math.abs(protein) < 0.5
                ? ''
                : ` Белка в среднем на ${nutritionDisplay(Math.abs(protein))} г ${protein > 0 ? 'больше' : 'меньше'} цели.`;
        return kcal + p;
    }
</script>

<div class="panel stack report-detail">
    <section class="report-section stack">
        <h3>Динамика веса</h3>
        {#if weight?.average != null && dots.length > 1}<div class="row spread">
                <span>{report.period === 7 ? 'Средний вес за неделю' : 'Средний вес за период'}</span><strong
                    >{round(weight.average)} кг</strong
                >
            </div>{/if}
        {#if weight?.change != null}<div class="row spread">
                <span
                    >{report.period === 7
                        ? 'Изменение веса за эту неделю'
                        : 'Изменение веса за этот период'}</span
                ><strong>{signed(weight.change)} кг</strong>
            </div>{:else}<small>Недостаточно данных для оценки изменения веса за период.</small>{/if}
        {#if dots.length > 1}
            <svg
                viewBox="0 0 320 166"
                class="report-weight-plot"
                role="img"
                aria-label="Измерения веса за период, кг"
            >
                {#each scale.ticks as tick}<line
                        x1="36"
                        x2="284"
                        y1={y(tick, scale.low, scale.high)}
                        y2={y(tick, scale.low, scale.high)}
                        stroke="var(--line)"
                    /><text x="30" y={y(tick, scale.low, scale.high) + 3} text-anchor="end"
                        >{round(tick)}</text
                    >{/each}
                <text x="30" y="12" text-anchor="end">кг</text>
                {#each dates as date}<line
                        x1={x(date, first, span)}
                        x2={x(date, first, span)}
                        y1="22"
                        y2="140"
                        stroke="var(--line)"
                        stroke-dasharray="3 3"
                    /><text x={x(date, first, span)} y="157" text-anchor="middle">{dateLabel(date)}</text
                    >{/each}
                {#if dots.length > 1}<polyline
                        points={dots.map((p) => `${p.x},${p.y}`).join(' ')}
                        fill="none"
                        stroke="var(--ink)"
                        stroke-width="1.5"
                    />{/if}
                {#each dots as p}<circle cx={p.x} cy={p.y} r="3.5" fill="var(--weight)" stroke="var(--ink)"
                        ><title>{fullDate(p.date)}: {round(p.value)} кг</title></circle
                    >{/each}
            </svg>
        {/if}
        {#if dots.length === 1}<small>{fullDate(dots[0].date)} · {round(dots[0].value)} кг</small>{/if}
        {#if dots.length > 1 && weight?.average_change != null}<div class="row spread">
                <span>Относительно {report.period === 7 ? 'прошлой недели' : 'предыдущего периода'}</span
                ><strong>{signed(weight.average_change)} кг</strong>
            </div>
            <small
                >{report.period === 7 ? 'На прошлой неделе:' : 'В предыдущем периоде:'}
                {round(weight.previous_average)} кг.</small
            >{:else if dots.length > 1 && weight}<small
                >Недостаточно данных для сравнения с предыдущим периодом.</small
            >{/if}
    </section>
    <section class="report-section stack">
        <h3>Среднее потребление за день</h3>
        {#if nutrition}
            {#if nutrition.actual && nutrition.target}
                {#each metrics as [key, label, unit]}<div class="stack report-metric" data-metric={key}>
                        <div class="row spread">
                            <span>{label}</span><strong
                                >{nutritionDisplay(nutrition.actual[key])} / {nutritionDisplay(
                                    nutrition.target[key],
                                )}
                                {unit}</strong
                            >
                        </div>
                        <div
                            class="progress"
                            aria-label={label}
                            aria-valuetext={`${nutritionDisplay(nutrition.actual[key])} из ${nutritionDisplay(nutrition.target[key])} ${unit}`}
                            role="progressbar"
                            aria-valuemin="0"
                            aria-valuemax="100"
                            aria-valuenow={Math.min(
                                100,
                                nutrition.target[key] > 0
                                    ? (nutrition.actual[key] / nutrition.target[key]) * 100
                                    : 0,
                            )}
                        >
                            <span
                                style:width={Math.min(
                                    100,
                                    nutrition.target[key] > 0
                                        ? (nutrition.actual[key] / nutrition.target[key]) * 100
                                        : 0,
                                ) + '%'}
                            ></span>
                        </div>
                        {#if nutrition.actual[key] > nutrition.target[key]}<small
                                >Выше цели на {nutritionDisplay(
                                    nutrition.actual[key] - nutrition.target[key],
                                )}
                                {unit}</small
                            >{/if}
                    </div>{/each}
            {:else if nutrition.complete_average}<small>Средние значения</small
                >{#each metrics as [key, label, unit]}<div class="row spread">
                        <span>{label}</span><strong
                            >{nutritionDisplay(nutrition.complete_average[key])} {unit}</strong
                        >
                    </div>{/each}
            {:else}<p class="muted">Недостаточно данных для расчёта средних значений.</p>{/if}
        {:else}<small>Отчёт сохранён в прежнем формате.</small
            >{#if report.logged && report.average}{#each metrics as [key, label, unit]}<div
                        class="row spread"
                    >
                        <span>{label}</span><strong>{nutritionDisplay(report.average[key])} {unit}</strong>
                    </div>{/each}{/if}{#if report.compared && report.difference}<small
                    >Отклонение от цели</small
                >{#each metrics as [key, label, unit]}<div class="row spread">
                        <span>{label}</span><strong
                            >{report.difference[key] > 0 ? '+' : ''}{nutritionDisplay(report.difference[key])}
                            {unit}</strong
                        >
                    </div>{/each}{/if}{/if}
    </section>
    <section class="report-section stack">
        <h3>{report.period === 7 ? 'Итоги недели' : 'Итоги периода'}</h3>
        {#if weight?.change != null}<p>
                {report.period === 7 ? 'За неделю' : 'За период'} вес {Math.abs(weight.change) < 0.05
                    ? 'не изменился'
                    : `${weight.change > 0 ? 'увеличился' : 'уменьшился'} на ${round(Math.abs(weight.change))} кг`}.
            </p>{/if}
        {#if nutrition?.actual && nutrition.target}<p>
                {nutritionConclusion(nutrition.actual, nutrition.target)}
            </p>{:else}<p>Недостаточно данных для сравнения питания с целью.</p>{/if}
    </section>
</div>
