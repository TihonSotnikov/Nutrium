<script lang="ts">
    import {onDestroy,tick} from 'svelte';
    import {round,nutritionDisplay,fullDate,type HistoryPoint} from './state';
    import {historyPreferences as preferences,setHistoryPeriod,buildHistoryGroups,historyChunkSlot,historyChunkCenter,historyGesture,type HistoryGroup as Group} from './history-inspection';
    import {axisScale,historyAverage,monthInitial,nutritionAverageEligible,periodCount,periods,type Period} from './history-model';
    export let points:HistoryPoint[]=[];
    export let metric:'kcal'|'weight';
    export let offset = 0;
    export let compact = false;
    export let settings: (() => void) | undefined = undefined;
    const colors = ['var(--plot-protein, var(--protein))', 'var(--plot-fat, var(--fat))', 'var(--plot-carbs, var(--carbs))'];
    const names = ['Белки', 'Жиры', 'Углеводы'];
    const viewWidth = 320;
    const plot = {left: 44, right: 311, top: 14, bottom: compact ? 153 : 186};
    const plotWidth=plot.right-plot.left;
    const formatters=new Map<string,Intl.DateTimeFormat>();
    const date=(v:string,options:Intl.DateTimeFormatOptions)=>{const key=JSON.stringify(options);let fmt=formatters.get(key);if(!fmt){fmt=new Intl.DateTimeFormat('ru-RU',{...options,timeZone:'UTC'});formatters.set(key,fmt);}return fmt.format(new Date(v+'T12:00:00Z'));};
    type Chunk={start:number;count:number;groups:Group[];neighbors:Group[];ticks:{index:number;label:string}[]};
    type Selection = {index:number; group?:Group; x:number};
    type Gesture={id:number;x:number;y:number;mode:'pending'|'pan'|'inspect';scroll:number};
    let timeHelp=false,scrollRevision=0;
    // Returning from reports or settings may restore a different calendar month.
    let monthCount=periodCount(points,30,Math.max(0,points.length-Math.round(offset)));
    let selection:Selection|null=null;
    let gesture:Gesture|null=null;
    let mouseDragging=false,adjusting=false;
    let hold:ReturnType<typeof setTimeout>;
    let scrollIdle:ReturnType<typeof setTimeout>;
    let chartScroll:HTMLDivElement;
    let viewport:HTMLDivElement;
    let scrollerWidth=0;
    $: period=$preferences[metric];
    $: availablePeriods=periods.filter(([p])=>metric!=='weight'||p!==1);
    $: periodLabel=periods.find(([p])=>p===period)![3];
    $: viewHeight = plot.bottom + (period === 30 ? 41 : 29);
    $: firstRecord = points.findIndex(point => point.actual[metric] != null ||
        (metric === 'kcal' && period !== 1 && point.target?.kcal != null));
    $: hasTimeline = points.length > 0 && (!settings || firstRecord >= 0);
    $: latestYear=Number(points.at(-1)?.date.slice(0,4)||0);
    $: earliestYear=Number(points[firstRecord]?.date.slice(0,4)||latestYear);
    // Keep x coordinates constant throughout a native scroll. A trailing
    // calendar-month interval can change length only once momentum settles.
    $: count=period===365?12:period===1?24:period===30?Math.max(1,monthCount||periodCount(points,30)):Math.max(1,Math.min(7,points.length));
    $: contentStart=period===365?earliestYear*12:firstRecord<0?contentEnd-count:period===1?firstRecord*24:Math.max(0,firstRecord-count+1);
    $: contentEnd=period===1?points.length*24:period===365?(latestYear+1)*12:points.length;
    $: totalSlots=Math.max(count,contentEnd-contentStart);
    $: maxOffset=Math.max(0,totalSlots-count);
    $: endIndex=points.length-(period===1?Math.round(offset/24):Math.round(offset));
    $: year=latestYear-Math.round(offset/12);
    $: visible=period===365?points.filter(p=>p.date.slice(0,4)===String(year)):points.slice(Math.max(0,endIndex-(period===1?1:count)),endIndex);
    $: day = period === 1 ? visible[0] : undefined;
    $: overview = period === 1 ? day?.actual[metric] : historyAverage(visible, metric);
    $: included = metric === 'kcal' && period !== 1 ? visible.filter(nutritionAverageEligible).length : 0;
    $: unit = metric === 'weight' ? 'кг' : 'ккал';
    $: untimed=day?(day.intraday?.untimed[metric]??(day.intraday?null:day.actual[metric])):null;
    $: column=plotWidth/count;
    $: data=hasTimeline?buildHistoryGroups(points,period,metric,contentStart,contentEnd):[];
    $: byIndex=new Map(data.map(group=>[group.index,group]));
    $: chunks=hasTimeline?buildChunks(byIndex,contentStart,totalSlots,count,period):[];
    // A remote outlier should not flatten this week's weight readings. Refit
    // after a pan, keeping the grid stationary during native momentum.
    let settledOffset = offset;
    $: scaleEnd = contentEnd - (period === 365 ? Math.round(settledOffset / 12) * 12 : Math.round(settledOffset));
    $: observations = metric === 'weight' ? data.filter(g => g.index >= scaleEnd - count && g.index < scaleEnd) : data;
    $: values = observations.flatMap(p => [p.value, p.target, p.mean]).filter((v): v is number => v !== null);
    $: scale = axisScale(values.length ? values : data.flatMap(p => p.value ?? []), metric);

    function selectionDate({index,group}:Selection, period:Period) {
        if (period === 365) {
            const month = String(index % 12 + 1).padStart(2, '0');
            return date(Math.floor(index / 12) + '-' + month + '-01', {month:'long',year:'numeric'});
        }
        if (!group) return '';
        return period === 1 ? fullDate(group.date) + ' · ' + group.hourLabel
            : date(group.date, {weekday:'short'}) + ', ' + fullDate(group.date);
    }

    // Only the caption moves inward at an edge. Keep its grid line and tap
    // target on the original observation, including the first/last Monday.
    function captionShift(position:number, offset:number, step:number, end:number) {
        const local = (position - end + offset) * step + plotWidth;
        if (local < 0 || local > plotWidth) return null;
        return Math.max(19, Math.min(plotWidth - 19, local)) - local;
    }

    function buildChunks(groups:Map<number,Group>,start:number,length:number,count:number,period:Period):Chunk[]{
        const result:Chunk[]=[];
        for(let base=start;base<start+length;base+=count){
            const size=Math.min(count,start+length-base);
            const items:Group[]=[],neighbors:Group[]=[],ticks:Chunk['ticks']=[];
            for(let index=base-1;index<=base+size;index++){
                const group=groups.get(index);
                if(group)neighbors.push(group);
                if(index<base||index>=base+size)continue;
                if(group)items.push(group);
                if(period===365)ticks.push({index:index+.5,label:monthInitial(index)});
                else if(period===1&&group&&index%6===0)ticks.push({index,label:group.hourLabel!.split('–')[0]});
                else if(group&&period===7)ticks.push({index:index+.5,label:date(group.date,{weekday:'short'})});
                else if(period===30&&group&&new Date(group.date+'T12:00:00Z').getUTCDay()===1)ticks.push({index:index+.5,label:date(group.date,{day:'numeric',month:'short'})});
            }
            result.push({start:base,count:size,groups:items,neighbors,ticks});
        }
        return result;
    }
    const x=(index:number,step:number,base:number)=>(index+.5-base)*step;
    const y=(v:number,low:number,high:number)=>plot.bottom-(v-low)/(high-low)*(plot.bottom-plot.top);
    function meanPath(data:Group[],step:number,min:number,max:number,base:number){
        let previous:{x:number;y:number;index:number}|null=null;
        return data.map(p=>{const v=p.mean;if(v===null){previous=null;return '';}const next={x:x(p.index,step,base),y:y(v,min,max),index:p.index};const mid=previous?(previous.x+next.x)/2:0;const cmd=previous&&previous.index+1===p.index?`C${mid} ${previous.y} ${mid} ${next.y} ${next.x} ${next.y}`:`M${next.x} ${next.y}`;previous=next;return cmd;}).join(' ');
    }
    function targetPath(data:Group[],step:number,low:number,high:number,base:number){
        let previous:Group|null=null,commands:string[]=[];
        for(const group of data){
            if(group.target===null){previous=null;continue;}
            const left=(group.index-base)*step,height=y(group.target,low,high);
            if(previous&&previous.index+1===group.index)commands.push('V'+height);
            else commands.push('M'+left+' '+height);
            commands.push('H'+(left+step));previous=group;
        }
        return commands.join(' ');
    }
    function range(values:HistoryPoint[]){
        if(!values.length)return '';
        const first=values[0].date,last=values[values.length-1].date;
        return first===last?fullDate(last):fullDate(first)+' — '+fullDate(last);
    }
    const format=(value:number|null|undefined)=>metric==='weight'?round(value):nutritionDisplay(value);
    function positionForOffset(node:HTMLDivElement, value:number) {
        // Use the rendered chunks so rounding cannot accumulate across years.
        const index = Math.max(contentStart, contentEnd - Math.round(value) - 1);
        const bounds = node.getBoundingClientRect();
        const center = historyChunkCenter(node, index, count, contentStart, contentEnd);
        node.scrollLeft += center - bounds.right + (.5 + Math.round(value) - value) * bounds.width / count;
    }
    function mountScroller(node:HTMLDivElement){
        let alive=true;
        const align=()=>{
            if(!alive||!node.clientWidth)return;
            scrollerWidth=node.clientWidth;
            if(offset>maxOffset)offset=settledOffset=maxOffset;
            positionForOffset(node,offset);
        };
        align();
        void tick().then(align);
        const observer=new ResizeObserver(()=>{
            if(node.clientWidth!==scrollerWidth){selection=null;align();}
        });
        observer.observe(node);
        return {destroy(){alive=false;observer.disconnect();}};
    }
    async function changePeriod(p:Period){
        if (p === period) return;
        cancel();clearTimeout(scrollIdle);offset=settledOffset=0;selection=null;timeHelp=false;monthCount=periodCount(points,30);
        // Recreate the actual native scroll container, canceling old momentum.
        scrollRevision++;
        setHistoryPeriod(metric,p);
        await tick();
    }
    function readOffset(node:HTMLDivElement) {
        const bounds = node.getBoundingClientRect();
        if (!bounds.width) return 0;
        const center = historyChunkCenter(node, contentEnd-1, count, contentStart, contentEnd);
        return Math.max(0, Math.min(maxOffset, .5 + (center - bounds.right) * count / bounds.width));
    }
    async function settleMonth(node:HTMLDivElement){
        if(period!==30||node!==chartScroll||gesture||adjusting)return;
        const anchor=Math.round(readOffset(node));
        const next=Math.max(1,periodCount(points,30,points.length-anchor));
        if(next===count)return;
        // Preserve the same rightmost logical day when the length of the
        // trailing calendar month changes, after native inertia has ended.
        adjusting=true;
        monthCount=next;
        offset=anchor;
        await tick();
        if (node === chartScroll) {
            positionForOffset(node, anchor);
            offset = readOffset(node);
            if (selection) chooseSlot(selection.index);
        }
        adjusting=false;
    }
    function scheduleSettle(node:HTMLDivElement){
        clearTimeout(scrollIdle);
        if (period === 30 || metric === 'weight') {
            scrollIdle = setTimeout(() => {
                if (node !== chartScroll) return;
                settledOffset = offset;
                void settleMonth(node);
            }, 200);
        }
    }
    function historyScroll(e:Event){
        const node=e.currentTarget as HTMLDivElement;
        if(adjusting||node!==chartScroll)return;
        const next=readOffset(node);
        if(Math.abs(next-offset)<.002)return;
        offset=next;
        selection=null;
        if(gesture?.mode==='pending'||gesture?.mode==='inspect')cancel();
        scheduleSettle(node);
    }
    function chooseSlot(index:number, toggle=false) {
        if (toggle && selection?.index === index) { selection = null; return; }
        const outer = viewport.getBoundingClientRect();
        const center = historyChunkCenter(chartScroll, index, count, contentStart, contentEnd);
        selection = {
            index, group:byIndex.get(index),
            x:Math.max(plot.left/viewWidth, Math.min(plot.right/viewWidth, (center-outer.left)/outer.width)) * 100,
        };
    }
    function selectAt(clientX:number, clientY:number, toggle=false) {
        const bounds = chartScroll.getBoundingClientRect();
        if (toggle && (clientX < bounds.left || clientX >= bounds.right || clientY < bounds.top || clientY > bounds.bottom)) {
            selection = null;
            return;
        }
        const caption = document.elementFromPoint(clientX,clientY)?.closest('[data-slot]');
        const index = caption && chartScroll.contains(caption)
            ? Number(caption.getAttribute('data-slot'))
            : historyChunkSlot(chartScroll, Math.max(bounds.left, Math.min(bounds.right-.01,clientX)), count, contentStart, contentEnd);
        chooseSlot(index,toggle);
    }
    function inspectWithKeyboard(event: KeyboardEvent) {
        if (event.key === 'Escape' && selection) {
            event.preventDefault();
            selection = null;
            return;
        }
        const key = event.key;
        if (!['ArrowLeft','ArrowRight','Home','End','PageUp','PageDown','Enter',' '].includes(key)) return;
        const bounds = chartScroll.getBoundingClientRect();
        const width = bounds.width / count;
        if (!width || !data.length) return;
        event.preventDefault();
        if (key === 'PageUp' || key === 'PageDown') {
            selection = null;
            chartScroll.scrollLeft += key === 'PageUp' ? -bounds.width : bounds.width;
            return;
        }
        if (selection && (key === 'Enter' || key === ' ')) {
            selection = null;
            return;
        }
        const first = historyChunkSlot(chartScroll,bounds.left+width/2,count,contentStart,contentEnd);
        const last = historyChunkSlot(chartScroll,bounds.right-width/2,count,contentStart,contentEnd);
        let index = Math.min(last, data[data.length-1].index);
        if (key === 'Home') index = first;
        else if (key === 'End') index = last;
        else if (selection) index = selection.index + (key === 'ArrowLeft' ? -1 : 1);
        index = Math.max(contentStart, Math.min(contentEnd-1, index));
        if (index < first || index > last) {
            if (period === 1 || period === 365) {
                positionForOffset(chartScroll, Math.floor((contentEnd-index-1)/count)*count);
            } else {
                const center = historyChunkCenter(chartScroll,index,count,contentStart,contentEnd);
                chartScroll.scrollLeft += center - (index < first ? bounds.left + width/2 : bounds.right - width/2);
            }
            offset = settledOffset = readOffset(chartScroll);
            scheduleSettle(chartScroll);
        }
        chooseSlot(index);
    }
    function outside(e:PointerEvent){
        if(selection&&(!viewport||!(e.target instanceof Node)||!viewport.contains(e.target)))selection=null;
    }
    function begin(id:number,x:number,y:number,mouse:boolean){
        cancel();
        gesture={id,x,y,mode:'pending',scroll:chartScroll.scrollLeft};
        hold=setTimeout(()=>{
            if(gesture?.id!==id)return;
            gesture.mode='inspect';gesture.scroll=chartScroll.scrollLeft;
            if(mouse)chartScroll.setPointerCapture(id);
            selectAt(gesture.x,gesture.y);
        },historyGesture.holdMs);
    }
    function start(e:PointerEvent){
        if(e.pointerType==='touch'||e.button!==0||!e.isPrimary||!data.length)return;
        begin(e.pointerId,e.clientX,e.clientY,true);
    }
    function move(e:PointerEvent){
        if(e.pointerType==='touch'||gesture?.id!==e.pointerId)return;
        const dx=e.clientX-gesture.x,dy=e.clientY-gesture.y;
        if(gesture.mode==='pending'){
            if(Math.abs(dy)>historyGesture.verticalThreshold&&Math.abs(dy)>=Math.abs(dx)){cancel();return;}
            if(Math.abs(dx)<=historyGesture.panThreshold||Math.abs(dx)<=Math.abs(dy))return;
            clearTimeout(hold);gesture.mode='pan';mouseDragging=true;selection=null;chartScroll.setPointerCapture(e.pointerId);
        }
        if(gesture.mode==='inspect')selectAt(e.clientX,e.clientY);
        else{chartScroll.scrollLeft=gesture.scroll-dx;}
    }
    function end(e:PointerEvent){
        if(e.pointerType==='touch'||gesture?.id!==e.pointerId)return;
        const mode=gesture.mode;
        cancel();
        if(mode==='pan'){
            // Re-enabling native snap after the pointer drag settles to the
            // nearest page. Starting a second scripted scroll races the snap.
            scheduleSettle(chartScroll);
        }else selectAt(e.clientX,e.clientY,mode==='pending');
    }
    function touchStart(e:TouchEvent){
        if(e.touches.length!==1||!data.length){interrupt();return;}
        const t=e.touches[0];begin(t.identifier,t.clientX,t.clientY,false);
    }
    function touchMove(e:TouchEvent){
        if(!gesture||e.touches.length!==1){interrupt();return;}
        const t=e.touches[0];if(t.identifier!==gesture.id)return;
        const dx=t.clientX-gesture.x,dy=t.clientY-gesture.y;
        if(gesture.mode==='pending'&&(Math.abs(dx)>historyGesture.panThreshold||Math.abs(dy)>historyGesture.panThreshold)){
            clearTimeout(hold);gesture.mode='pan';selection=null;
        }
        // Ordinary touch movement is entirely native, including momentum
        // and vertical scroll chaining. Only a deliberate long hold inspects.
        if(gesture.mode==='inspect'){
            if(!e.cancelable){cancel();selection=null;return;}
            e.preventDefault();
            selectAt(t.clientX,t.clientY);
        }
    }
    function touchEnd(e:TouchEvent){
        if(!gesture)return;
        const t=Array.from(e.changedTouches).find(t=>t.identifier===gesture?.id);if(!t)return;
        const mode=gesture.mode;
        cancel();
        if(mode!=='pan'){
            if(e.cancelable)e.preventDefault();
            selectAt(t.clientX,t.clientY,mode==='pending');
        }else scheduleSettle(chartScroll);
    }
    function cancel() {
        clearTimeout(hold);
        if (gesture && chartScroll) scheduleSettle(chartScroll);
        gesture = null;
        mouseDragging = false;
    }
    function interrupt() {
        if (gesture?.mode === 'inspect') selection = null;
        cancel();
    }
    onDestroy(()=>{cancel();clearTimeout(scrollIdle);});
</script>

<svelte:document on:pointerdown|capture={outside}/>
<div class="panel chart-tile" data-chart={metric} data-metric={metric}>
    <h2>{metric==='kcal'?'Калории и БЖУ':'Вес'}</h2>
    {#if settings}
        <p class="muted">Запись веса отключена.</p>
        <button class="full weight-settings" on:click={settings}>Включить запись веса</button>
    {/if}
    {#if hasTimeline}
    <div class="period-control history-period-control" style:--periods={availablePeriods.length} role="group" aria-label={'Период: '+(metric==='kcal'?'Калории и БЖУ':'Вес')}>
        {#each availablePeriods as [p,,full]}<button aria-label={full} aria-pressed={p===period} class:selected={p===period} on:click={()=>changePeriod(p)}>{full}</button>{/each}
    </div>
    <div class="chart-readout" class:inspecting={!!selection} aria-live="polite" aria-atomic="true">
        {#if selection}
            {@const p=selection.group}
            <div class="chart-selection selection-active">
                <strong class="reading-label">{period===365 && p?.value!=null?'Среднее за ':''}{selectionDate(selection,period)}</strong>
                <div class="reading-number" class:missing={p?.value==null}>
                    {#if p?.value==null}{metric==='weight' && period!==365?'Нет измерения':'Нет данных'}{:else}{format(p.value)} <span>{unit}</span>{/if}
                </div>
                {#if metric==='weight'}
                    {#if p?.mean!=null}<div>Среднее за {periodLabel} — {round(p.mean)} кг</div>{/if}
                {:else}
                    {#if p?.value!=null}
                        <div>Б {nutritionDisplay(p.nutrition.protein)} г · Ж {nutritionDisplay(p.nutrition.fat)} г · У {nutritionDisplay(p.nutrition.carbs)} г</div>
                    {/if}
                    {#if period===365}
                        {#if p?.excluded}<div>Исключено дней с записями — {p.excluded}</div>{/if}
                    {:else if p?.unfinished || p?.incomplete}
                        <div>{p.unfinished ? 'День не завершён.' : 'Записано не всё.'}{period === 1 ? '' : ' В среднее не входит.'}</div>
                    {/if}
                {/if}
            </div>
        {:else}
            <div class="chart-overview">
                <span class="reading-label">{period===1?'За день':'Среднее за '+periodLabel}</span>
                <div class="reading-number" class:missing={overview==null}>
                    {#if overview==null}{firstRecord<0?'Пока нет данных.':period===1?'Нет данных':'Нет данных для среднего'}{:else}{format(overview)} <span>{unit}</span>{/if}
                </div>
                <div class="chart-range">{period===365?String(year):range(visible)}</div>
                {#if included > 0}
                    <div>Учтено дней — {included} из {visible.length}</div>
                {:else if day && !day.closed}
                    <div>День не завершён.</div>
                {:else if day?.completeness === 'incomplete'}
                    <div>Записано не всё.</div>
                {/if}
            </div>
        {/if}
    </div>
    {#if chunks.length}
    <div class="history-viewport" bind:this={viewport}
        style:--plot-left={plot.left/viewWidth*100+'%'} style:--plot-right={(1-plot.right/viewWidth)*100+'%'}
        style:--plot-top={plot.top/viewHeight*100+'%'} style:--plot-bottom={(1-plot.bottom/viewHeight)*100+'%'}>
        <svg class="history-plot" viewBox={'0 0 '+viewWidth+' '+viewHeight} role="img" aria-label={metric==='kcal'?'График калорий и БЖУ, ккал':'График веса, кг'}>
            {#each scale.ticks as value}
                <line x1={plot.left} x2={plot.right} y1={y(value,scale.low,scale.high)} y2={y(value,scale.low,scale.high)} stroke="var(--line)"/>
                {#if firstRecord>=0 || metric==='kcal' && value===0}
                    <text x={plot.left-5} text-anchor="end" y={y(value,scale.low,scale.high)+3}>{format(value)}</text>
                {/if}
            {/each}
        </svg>
        {#if selection}<span class="chart-inspection selection-line" data-selected-index={selection.index} style:--selection-x={selection.x+'%'} aria-hidden="true"></span>{/if}
        <span hidden id={'chart-help-'+metric}>Используйте стрелки для выбора значения, Page Up и Page Down для прокрутки, Escape для отмены.</span>
        {#key scrollRevision}
            <!-- svelte-ignore a11y_no_noninteractive_tabindex a11y_no_noninteractive_element_interactions (The named chart region offers keyboard inspection in addition to pointer gestures.) -->
            <div class="history-scroll" data-nutrium-gesture-exclude data-nutrium-preview-scroll class:page-scroll={period===1||period===365} class:mouse-dragging={mouseDragging} bind:this={chartScroll} use:mountScroller on:scroll={historyScroll}
                role="region" aria-label={'Просмотр графика '+(metric==='weight'?'веса':'калорий и БЖУ')} aria-describedby={'chart-help-'+metric} tabindex="0"
                on:keydown={inspectWithKeyboard}
                on:pointerdown={start} on:pointermove={move} on:pointerup={end} on:pointerleave={e=>{if(e.pointerType!=='touch'&&gesture?.mode==='pending')cancel();}} on:pointercancel={e=>{if(e.pointerType!=='touch')interrupt();}} on:lostpointercapture={e=>{if(e.pointerType!=='touch')cancel();}}
                on:touchstart|passive={touchStart} on:touchmove|nonpassive={touchMove} on:touchend|nonpassive={touchEnd} on:touchcancel={interrupt} on:contextmenu|preventDefault>
                <div class="history-scroll-track" style:width={totalSlots/count*100+'%'}>
                    {#each chunks as chunk (chunk.start)}
                        {@const width=chunk.count*column}
                        {@const clipId='history-'+metric+'-'+chunk.start}
                        <div class="history-chunk" style:width={chunk.count/totalSlots*100+'%'}>
                            <svg viewBox={'0 0 '+width+' '+viewHeight} preserveAspectRatio="none" aria-hidden="true">
                                <defs><clipPath id={clipId}><rect x="0" y={plot.top-4} width={width} height={plot.bottom-plot.top+8}/></clipPath></defs>
                                {#each chunk.ticks as tick}
                                    {@const tickX=(tick.index-chunk.start)*column}
                                    <line x1={tickX} x2={tickX} y1={plot.top} y2={plot.bottom} stroke="var(--line)" stroke-dasharray="3 3"/>
                                    {#if period === 30}
                                        {@const shift = captionShift(tick.index,offset,column,contentEnd)}
                                        {@const words = tick.label.split(' ')}
                                        {#if shift !== null}
                                            <text data-slot={Math.floor(tick.index)} x={tickX+shift} y={plot.bottom+16} text-anchor="middle">{words[0]} <tspan x={tickX+shift} dy="14">{words[1]}</tspan></text>
                                        {/if}
                                    {:else}
                                        <text data-slot={Math.floor(tick.index)} x={tickX} y={plot.bottom+19} text-anchor={period===1&&tickX===0?'start':'middle'}>{tick.label}</text>
                                    {/if}
                                {/each}
                                <g class="history-series" clip-path={'url(#'+clipId+')'}>
                                    {#each chunk.groups as p (p.start)}
                                        {#if p.value!==null}
                                            {@const px=x(p.index,column,chunk.start)}
                                            {@const barWidth=column*.66}
                                            <g data-index={p.index} data-date={p.date} data-value={p.value}>
                                                <title>{p.hourLabel||fullDate(p.date)}: {round(p.value)}</title>
                                                {#if metric==='weight'}
                                                    <rect class="measurement" x={px-3.6} y={y(p.value,scale.low,scale.high)-3.6} width="7.2" height="7.2" fill="var(--plot-weight)"/>
                                                {:else if p.segments&&p.value>0}
                                                    {#each p.segments as segment,j}
                                                        {@const base=p.segments.slice(0,j).reduce((a,b)=>a+b,0)}
                                                        {#if segment>0}<rect x={px-barWidth/2} y={y(base+segment,scale.low,scale.high)} width={barWidth} height={y(base,scale.low,scale.high)-y(base+segment,scale.low,scale.high)} class="macro-bar" fill={colors[j]}/>{/if}
                                                    {/each}
                                                {:else}
                                                    <rect x={px-barWidth/2} y={Math.min(plot.bottom-1,y(p.value,scale.low,scale.high))} width={barWidth} height={Math.max(1,plot.bottom-y(p.value,scale.low,scale.high))} rx="1" fill="#9d919f"/>
                                                {/if}
                                            </g>
                                        {/if}
                                    {/each}
                                    {#if metric==='kcal'&&period!==1}
                                        <path d={targetPath(chunk.neighbors,column,scale.low,scale.high,chunk.start)} fill="none" stroke="var(--plot-target)" stroke-width="1.5" stroke-dasharray="4 2"/>
                                    {:else if metric==='weight'}
                                        <path d={meanPath(chunk.neighbors,column,scale.low,scale.high,chunk.start)} fill="none" stroke="var(--plot-mean)" stroke-width="1.5"/>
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
    {#if period===1&&untimed!==null}<div class="row"><small>Без времени записи: {format(untimed)} {metric==='weight'?'кг':'ккал'}</small><button class="info-button" aria-label="Почему без времени записи" aria-expanded={timeHelp} on:click={()=>timeHelp=!timeHelp}>i</button></div>{#if timeHelp}<small>Записи, добавленные за другой день, учитываются в дневном итоге, но не отображаются на почасовом графике, поскольку их точное время неизвестно.</small>{/if}{/if}
    {#if metric==='kcal'&&firstRecord>=0}
        <div class="row wrap chart-legend">{#each names as label,i}<small><span class="legend-swatch" style:background={colors[i]}></span>{label}</small>{/each}{#if data.some(p=>p.target!==null)}<small><span class="target-swatch"></span>Цель по калориям</small>{/if}{#if data.some(p=>p.value!==null&&p.value>0&&!p.segments)}<small><span class="legend-swatch" style:background="#9d919f"></span>Состав неизвестен</small>{/if}</div>
    {:else if metric==='weight'&&firstRecord>=0}
        <div class="row wrap chart-legend"><small><span class="weight-dot" style:background="var(--plot-weight)"></span>{period===365?'Средние за месяц':'Измерения'}</small>{#if data.some(p=>p.mean!==null)}<small><span class="weight-mean-swatch" style:background="var(--plot-mean)"></span>Среднее за {periodLabel}</small>{/if}</div>
    {/if}
    {:else if !settings}
        <div class="chart-empty"><p class="muted">Пока нет данных.</p></div>
    {/if}
</div>
<style>
    .chart-tile { container-type: inline-size; }
    .history-period-control { grid-template-columns: repeat(var(--periods), minmax(max-content, 1fr)); }
    .history-period-control button { white-space: nowrap; }
    .weight-settings { margin: .5rem 0 1rem; }
    .chart-readout {
        margin: 9px auto 0;
        padding: 10px;
        min-height: 6rem;
        line-height: 1.3;
        font-size: .79rem;
        font-variant-numeric: tabular-nums;
        color: var(--muted);
        transition: background-color .14s ease;
    }
    [data-chart=kcal] .chart-readout { min-height: 7.25rem; }
    .chart-overview, .chart-selection { display: grid; gap: .16rem; }
    .reading-label { font-weight: 580; }
    .reading-label::first-letter { text-transform: uppercase; }
    .reading-number {
        line-height: 2.2rem;
        min-height: 2.2rem;
        color: var(--reading-ink, var(--ink));
        font-size: var(--reading-size, 2rem);
        letter-spacing: -.035em;
        font-weight: var(--reading-weight, 780);
    }
    .reading-number span { font-size: .88rem; line-height: 1; letter-spacing: 0; font-weight: 650; }
    .reading-number.missing { font-size: 1.05rem; letter-spacing: -.01em; font-weight: 620; }
    .history-viewport { position: relative; margin: 8px auto 4px; isolation: isolate; }
    .history-plot { display: block; width: 100%; overflow: visible; pointer-events: none; user-select: none; }
    .history-viewport text { font-size: 12px; font-variant-numeric: tabular-nums; fill: var(--muted); }
    @container (max-width: 19rem) {
        /* Reserve a second line for exclusions so a tap cannot move the plot. */
        [data-chart=kcal] .chart-readout { min-height: calc(6.85rem + 22px); }
        .history-viewport text { font-size: 13px; }
    }
    @container (max-width: 12rem) {
        [data-chart=kcal] .history-period-control {
            grid-template-columns: repeat(2, minmax(0, 1fr));
            grid-auto-flow: row;
        }
        [data-chart=kcal] .chart-readout { min-height: calc(7.95rem + 22px); }
    }
    .history-scroll {
        position: absolute;
        inset: 0 var(--plot-right) 0 var(--plot-left);
        z-index: 2;
        direction: ltr;
        overflow: auto hidden;
        scrollbar-width: none;
        overscroll-behavior-x: contain;
        user-select: none;
        -webkit-user-select: none;
        -webkit-touch-callout: none;
        cursor: crosshair;
    }
    .history-scroll.mouse-dragging { cursor: grabbing; }
    .history-scroll:focus-visible { outline-offset: -2px; }
    .history-scroll::-webkit-scrollbar { display: none; }
    .history-scroll-track { display: flex; height: 100%; pointer-events: none; }
    .history-chunk { flex: none; height: 100%; }
    .history-chunk svg { display: block; width: 100%; height: 100%; overflow: visible; }
    .history-chunk text { pointer-events: auto; }
    .history-scroll.page-scroll:not(.mouse-dragging) { scroll-snap-type: x mandatory; }
    .page-scroll .history-chunk { scroll-snap-align: start; }
    .measurement { rx: var(--point-radius, 3.6px); stroke: var(--point-border, white); }
    .selection-line {
        position: absolute;
        z-index: 3;
        top: var(--plot-top);
        bottom: var(--plot-bottom);
        width: 1.5px;
        background: var(--guide-ink, var(--ink));
        left: var(--selection-x);
        transform: translateX(-50%);
        pointer-events: none;
    }
    .selection-line::before {
        content: '';
        position: absolute;
        left: 50%;
        transform: translate(-50%, -50%);
        width: 7px;
        height: 7px;
        background: inherit;
        border-radius: var(--guide-radius, 50%);
    }
    @media (prefers-reduced-motion: reduce) {
        .chart-readout { transition: none; }
    }
</style>
