<script lang="ts">
    import { onDestroy, tick } from 'svelte';
    import { round, nutritionDisplay, fullDate, type HistoryPoint } from '../../runtime/state';
    import {
        historyPreferences as preferences,
        setHistoryPeriod,
        buildHistoryGroups,
        historySlot,
        historyChunkSlot,
        historyChunkCenter,
        inspectHistoryGroup,
        historyGesture,
        type HistoryGroup as Group,
    } from '../../runtime/history-inspection';
    import {
        axisScale,
        historyAverage,
        monthInitial,
        periodCount,
        periods,
        type Period,
    } from '../../runtime/history-model';
    export let points: HistoryPoint[] = [];
    export let metric: 'kcal' | 'weight';
    const colors = ['var(--protein)', 'var(--fat)', 'var(--carbs)'];
    const names = ['Белки', 'Жиры', 'Углеводы'];
    const meanColor = '#673eb2';
    const viewWidth = 320,
        viewHeight = 179;
    const plot = { left: 38, right: 307, top: 14, bottom: 153 };
    const plotWidth = plot.right - plot.left;
    const formatters = new Map<string, Intl.DateTimeFormat>();
    const date = (v: string, options: Intl.DateTimeFormatOptions) => {
        const key = JSON.stringify(options);
        let fmt = formatters.get(key);
        if (!fmt) {
            fmt = new Intl.DateTimeFormat('ru-RU', { ...options, timeZone: 'UTC' });
            formatters.set(key, fmt);
        }
        return fmt.format(new Date(v + 'T12:00:00Z'));
    };
    type Chunk = {
        start: number;
        count: number;
        groups: Group[];
        neighbors: Group[];
        ticks: { index: number; label: string }[];
    };
    type Selection = { group: Group; x: number };
    type Gesture = {
        id: number;
        x: number;
        y: number;
        mode: 'pending' | 'pan' | 'inspect';
        scroll: number;
        mouse: boolean;
    };
    let timeHelp = false,
        offset = 0,
        monthCount = 0,
        scrollRevision = 0;
    let selection: Selection | null = null;
    let gesture: Gesture | null = null;
    let mouseDragging = false,
        adjusting = false;
    let keyboardScroll: number | null = null;
    let hold: ReturnType<typeof setTimeout>;
    let scrollIdle: ReturnType<typeof setTimeout>;
    let chartScroll: HTMLDivElement;
    let viewport: HTMLDivElement;
    let scrollerWidth = 0;
    $: period = $preferences[metric];
    $: availablePeriods = periods.filter(([p]) => metric !== 'weight' || p !== 1);
    $: periodLabel = periods.find(([p]) => p === period)![3];
    $: firstRecord = points.findIndex((point) => point.actual[metric] != null);
    $: hasRecords = firstRecord >= 0 || (metric === 'kcal' && points.some((point) => point.target));
    $: latestYear = Number(points.at(-1)?.date.slice(0, 4) || 0);
    $: earliestYear = Number(points[Math.max(0, firstRecord)]?.date.slice(0, 4) || latestYear);
    // Keep x coordinates constant throughout a native scroll. A trailing
    // calendar-month interval can change length only once momentum settles.
    $: count =
        period === 365
            ? 12
            : period === 1
              ? 24
              : period === 30
                ? Math.max(1, monthCount || periodCount(points, 30))
                : Math.max(1, Math.min(7, points.length));
    $: contentStart =
        period === 1
            ? Math.max(0, firstRecord) * 24
            : period === 365
              ? earliestYear * 12
              : Math.max(0, firstRecord - count + 1);
    $: contentEnd =
        period === 1 ? points.length * 24 : period === 365 ? (latestYear + 1) * 12 : points.length;
    $: totalSlots = Math.max(count, contentEnd - contentStart);
    $: maxOffset = Math.max(0, totalSlots - count);
    $: endIndex = points.length - (period === 1 ? Math.round(offset / 24) : Math.round(offset));
    $: year = latestYear - Math.round(offset / 12);
    $: visible =
        period === 365
            ? points.filter((p) => p.date.slice(0, 4) === String(year))
            : points.slice(Math.max(0, endIndex - (period === 1 ? 1 : count)), endIndex);
    $: day = period === 1 ? visible[0] : undefined;
    $: overviewValue = period === 1 ? day?.actual[metric] : historyAverage(visible, metric);
    $: untimed = day ? (day.intraday?.untimed[metric] ?? (day.intraday ? null : day.actual[metric])) : null;
    $: column = plotWidth / count;
    $: data = hasRecords ? buildHistoryGroups(points, period, metric, contentStart, contentEnd) : [];
    $: byIndex = new Map(data.map((group) => [group.index, group]));
    $: chunks = hasRecords ? buildChunks(byIndex, contentStart, totalSlots, count, period) : [];
    // A stable vertical scale prevents the bars and dots from jumping as
    // observations enter and leave the viewport during momentum scrolling.
    $: scale = axisScale(
        data.flatMap((p) => [p.value, p.target, p.mean]).filter((v): v is number => v !== null),
        metric,
    );

    function buildChunks(
        groups: Map<number, Group>,
        start: number,
        length: number,
        count: number,
        period: Period,
    ): Chunk[] {
        const result: Chunk[] = [];
        for (let base = start; base < start + length; base += count) {
            const size = Math.min(count, start + length - base);
            const items: Group[] = [],
                neighbors: Group[] = [],
                ticks: Chunk['ticks'] = [];
            for (let index = base - 1; index <= base + size; index++) {
                const group = groups.get(index);
                if (group) neighbors.push(group);
                if (index < base || index >= base + size) continue;
                if (group) items.push(group);
                if (period === 365) ticks.push({ index: index + 0.5, label: monthInitial(index) });
                else if (period === 1 && group && index % 6 === 0)
                    ticks.push({ index, label: group.hourLabel!.split('–')[0] });
                else if (group && period === 7)
                    ticks.push({ index: index + 0.5, label: date(group.date, { weekday: 'short' }) });
                else if (period === 30 && group && new Date(group.date + 'T12:00:00Z').getUTCDay() === 1)
                    ticks.push({
                        index: index + 0.5,
                        label: date(group.date, { day: 'numeric', month: 'short' }),
                    });
            }
            result.push({ start: base, count: size, groups: items, neighbors, ticks });
        }
        return result;
    }
    const x = (index: number, step: number, base: number) => (index + 0.5 - base) * step;
    const y = (v: number, low: number, high: number) =>
        plot.bottom - ((v - low) / (high - low)) * (plot.bottom - plot.top);
    function meanPath(data: Group[], step: number, min: number, max: number, base: number) {
        let previous: { x: number; y: number; index: number } | null = null;
        return data
            .map((p) => {
                const v = p.mean;
                if (v === null) {
                    previous = null;
                    return '';
                }
                const next = { x: x(p.index, step, base), y: y(v, min, max), index: p.index };
                const mid = previous ? (previous.x + next.x) / 2 : 0;
                const cmd =
                    previous && previous.index + 1 === p.index
                        ? `C${mid} ${previous.y} ${mid} ${next.y} ${next.x} ${next.y}`
                        : `M${next.x} ${next.y}`;
                previous = next;
                return cmd;
            })
            .join(' ');
    }
    function targetPath(data: Group[], step: number, low: number, high: number, base: number) {
        let previous: Group | null = null,
            commands: string[] = [];
        for (const group of data) {
            if (group.target === null) {
                previous = null;
                continue;
            }
            const left = (group.index - base) * step,
                height = y(group.target, low, high);
            if (previous && previous.index + 1 === group.index) commands.push('V' + height);
            else commands.push('M' + left + ' ' + height);
            commands.push('H' + (left + step));
            previous = group;
        }
        return commands.join(' ');
    }
    function range(values: HistoryPoint[]) {
        if (!values.length) return '';
        const first = values[0].date,
            last = values[values.length - 1].date;
        return first === last ? fullDate(last) : fullDate(first) + ' — ' + fullDate(last);
    }
    const format = (value: number | null | undefined) =>
        metric === 'weight' ? round(value) : nutritionDisplay(value);
    function positionForOffset(node: HTMLDivElement, value: number) {
        const width = node.clientWidth;
        if (!width) return;
        // The scroll surface uses LTR coordinates; zero offset is the most
        // recent observation at the right edge, independent of RTL quirks.
        node.scrollLeft = Math.max(0, node.scrollWidth - width - (value * width) / count);
    }
    function mountScroller(node: HTMLDivElement) {
        let alive = true;
        const align = () => {
            if (!alive || !node.clientWidth) return;
            scrollerWidth = node.clientWidth;
            positionForOffset(node, offset);
        };
        align();
        void tick().then(align);
        const observer = new ResizeObserver(() => {
            if (node.clientWidth !== scrollerWidth) {
                selection = null;
                align();
            }
        });
        observer.observe(node);
        node.addEventListener('keydown', inspectWithKeyboard);
        return {
            destroy() {
                alive = false;
                observer.disconnect();
                node.removeEventListener('keydown', inspectWithKeyboard);
            },
        };
    }
    function changePeriod(p: Period) {
        if (p === period) return;
        cancel();
        clearTimeout(scrollIdle);
        keyboardScroll = null;
        offset = 0;
        selection = null;
        monthCount = periodCount(points, 30);
        // Recreate the actual native scroll container, canceling old momentum.
        scrollRevision++;
        setHistoryPeriod(metric, p);
    }
    function readOffset(node: HTMLDivElement) {
        return Math.max(
            0,
            Math.min(
                maxOffset,
                ((node.scrollWidth - node.clientWidth - node.scrollLeft) * count) /
                    Math.max(1, node.clientWidth),
            ),
        );
    }
    async function settleMonth(node: HTMLDivElement) {
        if (period !== 30 || node !== chartScroll || gesture || adjusting) return;
        const anchor = Math.round(readOffset(node));
        const next = Math.max(1, periodCount(points, 30, points.length - anchor));
        if (next === count) return;
        // Preserve the same rightmost logical day when the length of the
        // trailing calendar month changes, after native inertia has ended.
        adjusting = true;
        monthCount = next;
        offset = anchor;
        await tick();
        if (node === chartScroll) positionForOffset(node, anchor);
        adjusting = false;
    }
    function scheduleSettle(node: HTMLDivElement) {
        clearTimeout(scrollIdle);
        if (period === 30) scrollIdle = setTimeout(() => void settleMonth(node), 220);
    }
    function historyScroll(e: Event) {
        const node = e.currentTarget as HTMLDivElement;
        if (adjusting || node !== chartScroll) return;
        const keepSelection = keyboardScroll !== null && Math.abs(node.scrollLeft - keyboardScroll) < 1;
        keyboardScroll = null;
        const next = readOffset(node);
        if (Math.abs(next - offset) < 0.002) return;
        offset = next;
        if (!keepSelection) selection = null;
        if (gesture?.mode === 'pending' || gesture?.mode === 'inspect') cancel();
        scheduleSettle(node);
    }
    function selectAt(clientX: number, clientY: number, toggle = false) {
        if (!chartScroll) return;
        const bounds = chartScroll.getBoundingClientRect();
        if (
            toggle &&
            (clientX < bounds.left ||
                clientX >= bounds.right ||
                clientY < bounds.top + (plot.top / viewHeight) * bounds.height ||
                clientY > bounds.top + (plot.bottom / viewHeight) * bounds.height)
        ) {
            selection = null;
            return;
        }
        const index = historyChunkSlot(chartScroll, clientX, count, contentStart, contentEnd);
        selectIndex(index, toggle);
    }
    function selectIndex(index: number, toggle = false) {
        const group = inspectHistoryGroup(byIndex, index, selection?.group, toggle);
        if (!group) {
            selection = null;
            return;
        }
        const outer = viewport.getBoundingClientRect();
        const center = historyChunkCenter(chartScroll, index, count, contentStart, contentEnd);
        selection = {
            group,
            x:
                Math.max(
                    plot.left / viewWidth,
                    Math.min(plot.right / viewWidth, (center - outer.left) / outer.width),
                ) * 100,
        };
    }
    function inspectWithKeyboard(event: KeyboardEvent) {
        if (event.key === 'Escape' && selection) {
            event.preventDefault();
            selection = null;
        }
        if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
        event.preventDefault();
        const width = chartScroll.clientWidth;
        const slot = width / count;
        const left = chartScroll.scrollLeft;
        const firstVisible = historySlot(slot / 2, width, count, left, contentStart, contentEnd);
        const lastVisible = historySlot(width - slot / 2, width, count, left, contentStart, contentEnd);
        const position =
            selection?.group.index ?? (event.key === 'ArrowLeft' ? lastVisible + 1 : firstVisible - 1);
        const next =
            event.key === 'Home'
                ? contentStart
                : event.key === 'End'
                  ? contentEnd - 1
                  : Math.min(
                        contentEnd - 1,
                        Math.max(contentStart, position + (event.key === 'ArrowLeft' ? -1 : 1)),
                    );
        const point = (next + 0.5 - contentStart) * slot;

        if (point < left || point >= left + width) {
            chartScroll.scrollLeft =
                period === 1 || period === 365
                    ? Math.floor((next - contentStart) / count) * width
                    : Math.max(0, point - width / 2);
            keyboardScroll = chartScroll.scrollLeft;
        }
        selectIndex(next);
    }
    function outside(e: PointerEvent) {
        if (selection && (!viewport || !(e.target instanceof Node) || !viewport.contains(e.target)))
            selection = null;
    }
    function begin(id: number, x: number, y: number, mouse: boolean) {
        cancel();
        clearTimeout(scrollIdle);
        gesture = { id, x, y, mode: 'pending', scroll: chartScroll.scrollLeft, mouse };
        hold = setTimeout(() => {
            if (gesture?.id !== id) return;
            gesture.mode = 'inspect';
            gesture.scroll = chartScroll.scrollLeft;
            if (mouse) chartScroll.setPointerCapture(id);
            selectAt(gesture.x, gesture.y);
        }, historyGesture.holdMs);
    }
    function start(e: PointerEvent) {
        if (e.pointerType === 'touch' || e.button !== 0 || !e.isPrimary || !data.length) return;
        begin(e.pointerId, e.clientX, e.clientY, true);
    }
    function move(e: PointerEvent) {
        if (e.pointerType === 'touch' || gesture?.id !== e.pointerId) return;
        const dx = e.clientX - gesture.x,
            dy = e.clientY - gesture.y;
        if (gesture.mode === 'pending') {
            if (Math.abs(dy) > historyGesture.verticalThreshold && Math.abs(dy) >= Math.abs(dx)) {
                cancel();
                return;
            }
            if (Math.abs(dx) <= historyGesture.panThreshold || Math.abs(dx) <= Math.abs(dy)) return;
            clearTimeout(hold);
            gesture.mode = 'pan';
            mouseDragging = true;
            selection = null;
            chartScroll.setPointerCapture(e.pointerId);
        }
        if (gesture.mode === 'inspect') selectAt(e.clientX, e.clientY);
        else {
            chartScroll.scrollLeft = gesture.scroll - dx;
        }
    }
    async function end(e: PointerEvent) {
        if (e.pointerType === 'touch' || gesture?.id !== e.pointerId) return;
        const mode = gesture.mode;
        const node = chartScroll;
        cancel();
        if (mode === 'pan') {
            await tick();
            if (!node.isConnected || node !== chartScroll) return;
            if (period === 1 || period === 365)
                node.scrollTo({
                    left:
                        Math.round(node.scrollLeft / node.clientWidth) * node.clientWidth,
                    behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth',
                });
            scheduleSettle(node);
        } else selectAt(e.clientX, e.clientY, mode === 'pending');
    }
    function touchStart(e: TouchEvent) {
        if (e.touches.length !== 1 || !data.length) {
            cancel();
            return;
        }
        const t = e.touches[0];
        begin(t.identifier, t.clientX, t.clientY, false);
    }
    function touchMove(e: TouchEvent) {
        if (!gesture || e.touches.length !== 1) {
            cancel();
            return;
        }
        const t = e.touches[0];
        if (t.identifier !== gesture.id) return;
        const dx = t.clientX - gesture.x,
            dy = t.clientY - gesture.y;
        if (
            gesture.mode === 'pending' &&
            (Math.abs(dx) > historyGesture.panThreshold || Math.abs(dy) > historyGesture.panThreshold)
        ) {
            clearTimeout(hold);
            gesture.mode = 'pan';
            selection = null;
        }
        // Ordinary touch movement is entirely native, including momentum
        // and vertical scroll chaining. Only a deliberate long hold inspects.
        if (gesture.mode === 'inspect') {
            if (!e.cancelable) {
                cancel();
                selection = null;
                return;
            }
            e.preventDefault();
            selectAt(t.clientX, t.clientY);
        }
    }
    function touchEnd(e: TouchEvent) {
        if (!gesture) return;
        const t = Array.from(e.changedTouches).find((t) => t.identifier === gesture?.id);
        if (!t) return;
        const mode = gesture.mode;
        cancel();
        if (mode !== 'pan') {
            if (e.cancelable) e.preventDefault();
            selectAt(t.clientX, t.clientY, mode === 'pending');
        } else scheduleSettle(chartScroll);
    }
    function cancel() {
        clearTimeout(hold);
        gesture = null;
        mouseDragging = false;
    }
    onDestroy(() => {
        cancel();
        clearTimeout(scrollIdle);
    });
</script>

<svelte:document on:pointerdown|capture={outside} />
<div class="panel chart-tile" data-metric={metric}>
    <h2>{metric === 'kcal' ? 'Калории и БЖУ' : 'Вес'}</h2>
    {#if hasRecords}
        <div
            class="period-control history-period-control"
            style:grid-template-columns={'repeat(' + availablePeriods.length + ',minmax(0,1fr))'}
            role="group"
            aria-label={'Период: ' + (metric === 'kcal' ? 'Калории и БЖУ' : 'Вес')}
        >
            {#each availablePeriods as [p, , full]}<button
                    aria-label={full}
                    aria-pressed={p === period}
                    class:selected={p === period}
                    on:click={() => changePeriod(p)}>{full}</button
                >{/each}
        </div>
        <div class="chart-readout">
            <div class="chart-overview" class:selection-active={!!selection}>
                <small>{period === 1 ? 'За день' : 'Среднее за ' + periodLabel}</small>
                <div class="metric big">
                    {overviewValue == null ? 'Нет данных' : format(overviewValue)}
                    {#if overviewValue != null}<small>{metric === 'kcal' ? 'ккал' : 'кг'}</small>{/if}
                </div>
                {#if visible.length}<small class="chart-range">{period === 365 ? String(year) : range(visible)}</small>{/if}
            </div>
            <div class="chart-selection" class:selection-active={!!selection} role="status" aria-atomic="true">
                {#if selection}
                    {@const p = selection.group}
                    <strong
                        >{period === 365
                            ? date(p.date, { month: 'long', year: 'numeric' })
                            : period === 1
                              ? fullDate(p.date) + ' · ' + p.hourLabel
                              : fullDate(p.date)}{period !== 365 && p.date !== p.end
                            ? ' — ' + fullDate(p.end)
                            : ''}</strong
                    >
                    <div class="selection-value">
                        {p.value === null
                            ? 'Нет данных'
                            : format(p.value) + ' ' + (metric === 'weight' ? 'кг' : 'ккал')}
                    </div>
                    {#if metric === 'kcal' && p.value !== null}
                        <small>Б {nutritionDisplay(p.nutrition.protein)} · Ж {nutritionDisplay(p.nutrition.fat)} · У {nutritionDisplay(p.nutrition.carbs)} г</small>
                    {:else if metric === 'weight' && p.mean !== null}
                        <small>Среднее за {periodLabel}: {round(p.mean)} кг</small>
                    {/if}
                    {#if period === 365 && p.value !== null}<small>Среднее за месяц</small>{/if}
                    {#if metric === 'kcal' && p.value !== null && period !== 365}
                        {#if p.unfinished}<small>День ещё не завершён · не входит в среднее</small>
                        {:else if p.incomplete}<small>Записано не всё · не входит в среднее</small>{/if}
                    {:else if metric === 'kcal' && p.excluded}
                        <small>Исключено дней: {p.excluded}</small>
                    {/if}
                {/if}
            </div>
        </div>
        {#if chunks.length}
            <span class="sr-only" id={'a-chart-help-' + metric}
                >Используйте стрелки для просмотра значений.</span
            >
            <div
                class="history-viewport"
                style:--plot-left={100 * plot.left / viewWidth + '%'}
                style:--plot-right={100 * (1 - plot.right / viewWidth) + '%'}
                style:--plot-bottom={100 * (1 - plot.bottom / viewHeight) + '%'}
                bind:this={viewport}
            >
                <svg
                    class="history-plot"
                    viewBox={'0 0 ' + viewWidth + ' ' + viewHeight}
                    role="img"
                    aria-label={metric === 'kcal' ? 'График калорий и БЖУ, ккал' : 'График веса, кг'}
                >
                    {#each scale.ticks as value}<line
                            x1={plot.left}
                            x2={plot.right}
                            y1={y(value, scale.low, scale.high)}
                            y2={y(value, scale.low, scale.high)}
                            stroke="var(--line)"
                        /><text x={plot.left - 5} text-anchor="end" y={y(value, scale.low, scale.high) + 3}
                            >{format(value)}</text
                        >{/each}
                </svg>
                {#if selection}
                    <span
                        class="selection-line"
                        style:--selection-x={selection.x + '%'}
                        data-selected-index={selection.group.index}
                        aria-hidden="true"
                    ></span>
                {/if}
                {#key scrollRevision}
                    <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
                    <div
                        class="history-scroll"
                        class:month-history-scroll={period === 30}
                        class:page-scroll={period === 1 || period === 365}
                        class:mouse-dragging={mouseDragging}
                        data-nutrium-gesture-exclude
                        bind:this={chartScroll}
                        use:mountScroller
                        on:scroll={historyScroll}
                        role="region"
                        aria-label="Просмотр графика"
                        aria-describedby={'a-chart-help-' + metric}
                        tabindex="0"
                        on:pointerdown={start}
                        on:pointermove={move}
                        on:pointerup={end}
                        on:pointerleave={(e) => {
                            if (e.pointerType !== 'touch' && gesture?.mode === 'pending') cancel();
                        }}
                        on:pointercancel={(e) => {
                            if (e.pointerType !== 'touch') cancel();
                        }}
                        on:lostpointercapture={(e) => {
                            if (e.pointerType !== 'touch') cancel();
                        }}
                        on:touchstart|passive={touchStart}
                        on:touchmove|nonpassive={touchMove}
                        on:touchend|nonpassive={touchEnd}
                        on:touchcancel={cancel}
                        on:contextmenu|preventDefault
                    >
                        <div class="history-scroll-track" style:width={(totalSlots / count) * 100 + '%'}>
                            {#each chunks as chunk (chunk.start)}
                                {@const width = chunk.count * column}
                                {@const clipId = 'history-' + metric + '-' + chunk.start}
                                <div
                                    class="history-chunk"
                                    style:width={(chunk.count / totalSlots) * 100 + '%'}
                                >
                                    <svg
                                        viewBox={'0 0 ' + width + ' ' + viewHeight}
                                        preserveAspectRatio="none"
                                        aria-hidden="true"
                                    >
                                        <defs
                                            ><clipPath id={clipId}
                                                ><rect
                                                    x="0"
                                                    y={plot.top - 4}
                                                    {width}
                                                    height={plot.bottom - plot.top + 8}
                                                /></clipPath
                                            ></defs
                                        >
                                        {#each chunk.ticks as tick}
                                            {@const tickX = (tick.index - chunk.start) * column}
                                            <line
                                                x1={tickX}
                                                x2={tickX}
                                                y1={plot.top}
                                                y2={plot.bottom}
                                                stroke="var(--line)"
                                                stroke-dasharray="3 3"
                                            />
                                            <text
                                                x={tickX}
                                                y={viewHeight - 7}
                                                text-anchor={period === 1 && tickX === 0 ? 'start' : 'middle'}
                                                >{tick.label}</text
                                            >
                                        {/each}
                                        <g class="history-series" clip-path={'url(#' + clipId + ')'}>
                                            {#each chunk.groups as p (p.start)}
                                                {#if p.value !== null}
                                                    {@const px = x(p.index, column, chunk.start)}
                                                    {@const barWidth = column * 0.72}
                                                    <g
                                                        class:excluded={metric === 'kcal' &&
                                                            period !== 365 &&
                                                            !!(p.incomplete || p.unfinished)}
                                                        data-index={p.index}
                                                        data-date={p.date}
                                                        data-value={p.value}
                                                    >
                                                        <title
                                                            >{p.hourLabel || fullDate(p.date)}: {round(
                                                                p.value,
                                                            )}</title
                                                        >
                                                        {#if metric === 'weight'}
                                                            <circle
                                                                cx={px}
                                                                cy={y(p.value, scale.low, scale.high)}
                                                                r={4}
                                                                fill="var(--weight)"
                                                                stroke="var(--ink)"
                                                                stroke-width="1.25"
                                                            />
                                                        {:else if p.segments && p.value > 0}
                                                            {#each p.segments as segment, j}
                                                                {@const base = p.segments
                                                                    .slice(0, j)
                                                                    .reduce((a, b) => a + b, 0)}
                                                                {#if segment > 0}<rect
                                                                        x={px - barWidth / 2}
                                                                        y={y(
                                                                            base + segment,
                                                                            scale.low,
                                                                            scale.high,
                                                                        )}
                                                                        width={barWidth}
                                                                        height={y(
                                                                            base,
                                                                            scale.low,
                                                                            scale.high,
                                                                        ) -
                                                                            y(
                                                                                base + segment,
                                                                                scale.low,
                                                                                scale.high,
                                                                            )}
                                                                        fill={colors[j]}
                                                                        stroke="var(--ink)"
                                                                        stroke-width=".65"
                                                                    />{/if}
                                                            {/each}
                                                        {:else}
                                                            <rect
                                                                x={px - barWidth / 2}
                                                                y={Math.min(
                                                                    plot.bottom - 1,
                                                                    y(p.value, scale.low, scale.high),
                                                                )}
                                                                width={barWidth}
                                                                height={Math.max(
                                                                    1,
                                                                    plot.bottom -
                                                                        y(p.value, scale.low, scale.high),
                                                                )}
                                                                rx="1"
                                                                fill={p.value === 0
                                                                    ? 'var(--ink)'
                                                                    : '#aaa0ac'}
                                                            />
                                                        {/if}
                                                    </g>
                                                {/if}
                                            {/each}
                                            {#if metric === 'kcal' && period !== 1}
                                                <path
                                                    d={targetPath(
                                                        chunk.neighbors,
                                                        column,
                                                        scale.low,
                                                        scale.high,
                                                        chunk.start,
                                                    )}
                                                    fill="none"
                                                    stroke="var(--ink)"
                                                    stroke-width="1.5"
                                                    stroke-dasharray="4 2"
                                                />
                                            {:else if metric === 'weight'}
                                                <path
                                                    d={meanPath(
                                                        chunk.neighbors,
                                                        column,
                                                        scale.low,
                                                        scale.high,
                                                        chunk.start,
                                                    )}
                                                    fill="none"
                                                    stroke={meanColor}
                                                    stroke-width="1.5"
                                                />
                                            {/if}
                                        </g>
                                    </svg>
                                </div>
                            {/each}
                        </div>
                    </div>
                {/key}
            </div>
        {/if}
        {#if period === 1 && untimed !== null}<div class="row">
                <small>Без времени записи: {format(untimed)} {metric === 'weight' ? 'кг' : 'ккал'}</small
                ><button
                    class="info-button"
                    aria-label="Почему без времени записи"
                    aria-expanded={timeHelp}
                    on:click={() => (timeHelp = !timeHelp)}>i</button
                >
            </div>
            {#if timeHelp}<small
                    >Записи, добавленные за другой день, учитываются в дневном итоге, но не отображаются на
                    почасовом графике, поскольку их точное время неизвестно.</small
                >{/if}{/if}
        {#if metric === 'kcal' && data.length}
            <div class="row wrap chart-legend">
                {#each names as label, i}<small
                        ><span class="legend-swatch" style:background={colors[i]}></span>{label}</small
                    >{/each}{#if data.some((p) => p.target !== null)}<small
                        ><span class="target-swatch"></span>Цель</small
                    >{/if}{#if data.some((p) => p.value !== null && p.value > 0 && !p.segments)}<small
                        ><span class="legend-swatch" style:background="#aaa0ac"></span>Состав неизвестен</small
                    >{/if}
            </div>
        {:else if metric === 'weight'}
            <div class="row wrap chart-legend">
                <small
                    ><span class="weight-dot" style:background="var(--weight)"></span>{period === 365
                        ? 'Средние за месяц'
                        : 'Измерения'}</small
                >{#if data.some((p) => p.mean !== null)}<small
                        ><span class="weight-mean-swatch" style:background={meanColor}></span>Среднее за {periodLabel}</small
                    >{/if}
            </div>
        {/if}
    {:else}
        <div class="chart-empty">
            <p>Пока нет данных.</p>
        </div>
    {/if}
</div>
