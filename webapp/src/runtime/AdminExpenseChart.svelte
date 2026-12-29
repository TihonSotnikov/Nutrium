
<script lang="ts">
    import {onDestroy,tick} from 'svelte';
    import {fullDate} from './state';
    import {groups,costScale,rub,confirmedText,uncertainText,aggregateCosts,providerName,providerColor,type ExpenseDay,type ExpenseGroup as Group} from './expense-model';
    import {historyChunkSlot,historyChunkCenter,inspectHistoryGroup,historyGesture} from './history-inspection';
    import {monthInitial,periodCount,periods,type Period} from './history-model';
    export let points:ExpenseDay[]=[];
    export let providers:string[]=[];
    export let enabled:string[]=[];
    export let period:Period=7;
    export let onPeriod:(p:Period)=>void=()=>{};
    export let onRange:(start:string,end:string)=>void=()=>{};
    export let onToggle:(provider:string)=>void=()=>{};
    $: colors=enabled.map(providerColor);
    const viewWidth=320,viewHeight=216;
    const plot={left:34,right:286,top:14,bottom:186};
    const plotWidth=plot.right-plot.left;
    const formatters=new Map<string,Intl.DateTimeFormat>();
    const date=(v:string,options:Intl.DateTimeFormatOptions)=>{const key=JSON.stringify(options);let fmt=formatters.get(key);if(!fmt){fmt=new Intl.DateTimeFormat('ru-RU',{...options,timeZone:'UTC'});formatters.set(key,fmt);}return fmt.format(new Date(v+'T12:00:00Z'));};
    type Chunk={start:number;count:number;groups:Group[];neighbors:Group[];ticks:{index:number;label:string}[]};
    type Selection={group:Group;x:number};
    type Gesture={id:number;x:number;y:number;mode:'pending'|'pan'|'inspect';scroll:number;mouse:boolean};
    let offset=0,monthCount=0,scrollRevision=0;
    let selection:Selection|null=null;
    let gesture:Gesture|null=null;
    let mouseDragging=false,adjusting=false;
    let hold:ReturnType<typeof setTimeout>;
    let scrollIdle:ReturnType<typeof setTimeout>;
    let chartScroll:HTMLDivElement;
    let viewport:HTMLDivElement;
    let scrollerWidth=0;
    const availablePeriods=periods;
    $: firstRecord=points.length?0:-1;
    $: hasRecords=points.length>0;
    $: latestYear=Number(points.at(-1)?.date.slice(0,4)||0);
    $: earliestYear=Number(points[firstRecord]?.date.slice(0,4)||latestYear);
    // Keep x coordinates constant throughout a native scroll. A trailing
    // calendar-month interval can change length only once momentum settles.
    $: count=period===365?12:period===1?24:period===30?Math.max(1,monthCount||periodCount(points,30)):Math.max(1,Math.min(7,points.length));
    $: contentStart=period===1?Math.max(0,firstRecord)*24:period===365?earliestYear*12:Math.max(0,firstRecord-count+1);
    $: contentEnd=period===1?points.length*24:period===365?(latestYear+1)*12:points.length;
    $: totalSlots=Math.max(count,contentEnd-contentStart);
    $: maxOffset=Math.max(0,totalSlots-count);
    $: endIndex=points.length-(period===1?Math.round(offset/24):Math.round(offset));
    $: year=latestYear-Math.round(offset/12);
    $: visible=period===365?points.filter(p=>p.date.slice(0,4)===String(year)):points.slice(Math.max(0,endIndex-(period===1?1:count)),endIndex);
    $: overview=aggregateCosts(visible.flatMap(p=>p.hours.flat()).filter(b=>enabled.includes(b.provider)));
    $: if(visible.length)onRange(visible[0].date,visible.at(-1)!.date);
    $: column=plotWidth/count;
    $: data=hasRecords?groups(points,period,enabled).filter(p=>p.index>=contentStart&&p.index<contentEnd):[];
    $: selection=refreshSelection(selection,byIndex);
    function refreshSelection(old:Selection|null,byIndex:Map<number,Group>){const group=old&&byIndex.get(old.group.index);return group&&old?{group,x:old.x}:null;}
    $: byIndex=new Map(data.map(group=>[group.index,group]));
    $: chunks=hasRecords?buildChunks(byIndex,contentStart,totalSlots,count,period):[];
    // A stable vertical scale prevents the bars and dots from jumping as
    // observations enter and leave the viewport during momentum scrolling.
    $: scale=costScale(data.map(p=>p.value));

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
                else if(group&&new Date(group.date+'T12:00:00Z').getUTCDay()===1)ticks.push({index:index+.5,label:date(group.date,{day:'numeric',month:'short'})});
            }
            result.push({start:base,count:size,groups:items,neighbors,ticks});
        }
        return result;
    }
    const x=(index:number,step:number,base:number)=>(index+.5-base)*step;
    const y=(v:number,low:number,high:number)=>plot.bottom-(v-low)/(high-low)*(plot.bottom-plot.top);
    function range(values:ExpenseDay[]){
        if(!values.length)return '';
        const first=values[0].date,last=values[values.length-1].date;
        return first===last?fullDate(last):fullDate(first)+' — '+fullDate(last);
    }
    const format=rub;
    function positionForOffset(node:HTMLDivElement,value:number){
        const width=node.clientWidth;
        if(!width)return;
        // The scroll surface uses LTR coordinates; zero offset is the most
        // recent observation at the right edge, independent of RTL quirks.
        node.scrollLeft=Math.max(0,node.scrollWidth-width-value*width/count);
    }
    function mountScroller(node:HTMLDivElement){
        let alive=true;
        const align=()=>{
            if(!alive||!node.clientWidth)return;
            scrollerWidth=node.clientWidth;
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
        cancel();clearTimeout(scrollIdle);offset=0;selection=null;monthCount=periodCount(points,30);
        // Recreate the actual native scroll container, canceling old momentum.
        scrollRevision++;
        period=p;onPeriod(p);
        await tick();
    }
    function readOffset(node:HTMLDivElement){
        return Math.max(0,Math.min(maxOffset,(node.scrollWidth-node.clientWidth-node.scrollLeft)*count/Math.max(1,node.clientWidth)));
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
        if(node===chartScroll)positionForOffset(node,anchor);
        adjusting=false;
    }
    function scheduleSettle(node:HTMLDivElement){
        clearTimeout(scrollIdle);
        if(period===30)scrollIdle=setTimeout(()=>void settleMonth(node),220);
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
    function selectAt(clientX:number,clientY:number,toggle=false){
        if(!chartScroll)return;
        const bounds=chartScroll.getBoundingClientRect();
        const outer=viewport.getBoundingClientRect();
        if(toggle&&(clientX<bounds.left||clientX>=bounds.right||clientY<bounds.top+plot.top/viewHeight*bounds.height||clientY>bounds.top+plot.bottom/viewHeight*bounds.height)){selection=null;return;}
        const index=historyChunkSlot(chartScroll,clientX,count,contentStart,contentEnd);
        const group=inspectHistoryGroup(byIndex,index,selection?.group,toggle);
        if(!group){selection=null;return;}
        // One immutable selection snapshot drives both text and guide.
        // Never index a changing, filtered array or animate an old guide.
        const center=historyChunkCenter(chartScroll,index,count,contentStart,contentEnd);
        selection={group,x:Math.max(plot.left/viewWidth,Math.min(plot.right/viewWidth,(center-outer.left)/outer.width))*100};
    }
    function outside(e:PointerEvent){
        if(selection&&(!viewport||!(e.target instanceof Node)||!viewport.contains(e.target)))selection=null;
    }
    function begin(id:number,x:number,y:number,mouse:boolean){
        cancel();clearTimeout(scrollIdle);
        gesture={id,x,y,mode:'pending',scroll:chartScroll.scrollLeft,mouse};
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
    async function end(e:PointerEvent){
        if(e.pointerType==='touch'||gesture?.id!==e.pointerId)return;
        const mode=gesture.mode;
        cancel();
        if(mode==='pan'){
            await tick();
            if(period===1||period===365)chartScroll.scrollTo({left:Math.round(chartScroll.scrollLeft/chartScroll.clientWidth)*chartScroll.clientWidth,behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'});
            scheduleSettle(chartScroll);
        }else selectAt(e.clientX,e.clientY,mode==='pending');
    }
    function touchStart(e:TouchEvent){
        if(e.touches.length!==1||!data.length){cancel();return;}
        const t=e.touches[0];begin(t.identifier,t.clientX,t.clientY,false);
    }
    function touchMove(e:TouchEvent){
        if(!gesture||e.touches.length!==1){cancel();return;}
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
    function cancel(){clearTimeout(hold);gesture=null;mouseDragging=false;}
    onDestroy(()=>{cancel();clearTimeout(scrollIdle);});
</script>

<svelte:document on:pointerdown|capture={outside}/>
<div class="panel chart-tile expense-chart" data-metric="expense">
    <h2>Расходы на API</h2>
    {#if hasRecords}
    <div class="period-control history-period-control" style:grid-template-columns={'repeat('+availablePeriods.length+',minmax(0,1fr))'} role="group" aria-label="Период расходов">
        {#each availablePeriods as [p,label,full]}<button aria-label={full} aria-pressed={p===period} class:selected={p===period} on:click={()=>changePeriod(p)}>{full}</button>{/each}
    </div>
    <div class="chart-overview" class:selection-active={!!selection}>
        <small>Подтверждённые расходы за период</small>
        <div class="metric big" data-expense-total>{confirmedText(overview)}</div>
        {#if overview.unknown}<small>{uncertainText(overview)}</small>{/if}
    </div>
    {#if visible.length}<small class="chart-range" class:selection-active={!!selection}>{period===365?String(year):range(visible)}</small>{/if}
    {#if chunks.length}
    <div class="history-viewport" bind:this={viewport}>
        <svg class="history-plot" viewBox={'0 0 '+viewWidth+' '+viewHeight} role="img" aria-label="График подтверждённых расходов, ₽">
            {#each scale.ticks as value}<line x1={plot.left} x2={plot.right} y1={y(value,scale.low,scale.high)} y2={y(value,scale.low,scale.high)} stroke="var(--line,#aaa5)"/><text x={plot.left-5} text-anchor="end" y={y(value,scale.low,scale.high)+3}>{format(value)}</text>{/each}
        </svg>
        {#if selection}
            {#key selection.group.start}
                {@const p=selection.group}
                <div class="chart-inspection" style:--selection-x={selection.x+'%'} data-selected-index={p.index}>
                    <span class="selection-line" aria-hidden="true"></span>
                    <div class="chart-selection" aria-live="polite">
                        <strong>{period===365?date(p.date,{month:'long',year:'numeric'}):period===1?fullDate(p.date)+' · '+p.hourLabel:fullDate(p.date)}{period!==365&&p.date!==p.end?' — '+fullDate(p.end):''}</strong>
                        <div class="selection-value">{confirmedText({...p,reported:p.value})}</div>
                        {#each enabled as id,i}<small>{providerName(id)}: {confirmedText(p.costs[i])}</small>{/each}
                        {#if p.unknown}<small>{uncertainText(p)}</small>{/if}
                    </div>
                </div>
            {/key}
        {/if}
        {#key scrollRevision}
            <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
            <div class="history-scroll" data-nutrium-gesture-exclude class:month-history-scroll={period===30} class:page-scroll={period===1||period===365} class:mouse-dragging={mouseDragging} bind:this={chartScroll} use:mountScroller on:scroll={historyScroll}
                role="region" aria-label="Прокрутка графика" tabindex="0"
                on:pointerdown={start} on:pointermove={move} on:pointerup={end} on:pointerleave={e=>{if(e.pointerType!=='touch'&&gesture?.mode==='pending')cancel();}} on:pointercancel={e=>{if(e.pointerType!=='touch')cancel();}} on:lostpointercapture={e=>{if(e.pointerType!=='touch')cancel();}}
                on:touchstart|passive={touchStart} on:touchmove|nonpassive={touchMove} on:touchend|nonpassive={touchEnd} on:touchcancel={cancel} on:contextmenu|preventDefault>
                <div class="history-scroll-track" style:width={totalSlots/count*100+'%'}>
                    {#each chunks as chunk (chunk.start)}
                        {@const width=chunk.count*column}
                        {@const clipId='expense-history-'+chunk.start}
                        <div class="history-chunk" style:width={chunk.count/totalSlots*100+'%'}>
                            <svg viewBox={'0 0 '+width+' '+viewHeight} preserveAspectRatio="none" aria-hidden="true">
                                <defs><clipPath id={clipId}><rect x="0" y={plot.top-4} width={width} height={plot.bottom-plot.top+8}/></clipPath></defs>
                                {#each chunk.ticks as tick}
                                    {@const tickX=(tick.index-chunk.start)*column}
                                    <line x1={tickX} x2={tickX} y1={plot.top} y2={plot.bottom} stroke="var(--line,#aaa5)" stroke-dasharray="3 3"/>
                                    <text x={tickX} y="205" text-anchor={period===1&&tickX===0?'start':'middle'}>{tick.label}</text>
                                {/each}
                                <g class="history-series" clip-path={'url(#'+clipId+')'}>
                                    {#each chunk.groups as p (p.start)}
                                        {#if p.value!==null}
                                            {@const px=x(p.index,column,chunk.start)}
                                            {@const barWidth=column*.66}
                                            <g data-index={p.index} data-date={p.date} data-value={p.value}>
                                                <title>{p.hourLabel||fullDate(p.date)}: {confirmedText({...p,reported:p.value})}</title>
                                                {#each p.segments as segment,j}
                                                    {@const base=p.segments.slice(0,j).reduce((a,b)=>a+b,0)}
                                                    {#if segment>0}<rect x={px-barWidth/2} y={y(base+segment,scale.low,scale.high)} width={barWidth} height={y(base,scale.low,scale.high)-y(base+segment,scale.low,scale.high)} fill={colors[j]}/>{/if}
                                                {/each}
                                            </g>
                                        {/if}
                                    {/each}
                                </g>
                            </svg>
                        </div>
                    {/each}
                </div>
            </div>
        {/key}
    </div>
    {/if}
    <div class="row wrap chart-legend expense-filters">{#each providers as id}<button type="button" aria-pressed={enabled.includes(id)} class:selected={enabled.includes(id)} on:click={()=>onToggle(id)}><span class="legend-swatch" style:background={providerColor(id)}></span>{providerName(id)}</button>{/each}</div>
    <small>График показывает только подтверждённые суммы в рублях. История до 90 дней; крайний день может быть неполным. Nodul: 1 PnP = 100 ₽, без комиссий пополнения.</small>
    {:else}<p class="muted">Пока нет данных.</p>{/if}
</div>

<style>
 .expense-chart .selection-active{visibility:hidden}
 .expense-chart .chart-overview{display:grid;gap:3px}
 .expense-chart .chart-range{display:block;margin-top:3px}
 .expense-chart .history-viewport{position:relative;isolation:isolate;margin-top:8px;max-width:none}
 .expense-chart .history-plot{display:block;width:100%;height:auto;overflow:visible}
 .expense-chart .history-scroll{position:absolute;inset:0 10.625%;overflow-x:auto;overflow-y:hidden;touch-action:pan-x pan-y;scrollbar-width:none;z-index:2;direction:ltr}
 .expense-chart .history-scroll::-webkit-scrollbar{display:none}
 .expense-chart .history-scroll-track{display:flex;height:100%;pointer-events:none}
 .expense-chart .history-chunk{height:100%;flex-shrink:0}
 .expense-chart .history-chunk svg{width:100%;height:100%;display:block}
 .expense-chart .history-scroll.page-scroll:not(.mouse-dragging){scroll-snap-type:x mandatory}
 .expense-chart .history-scroll.page-scroll .history-chunk{scroll-snap-align:start}
 .expense-chart .history-viewport text{font-size:9px;fill:currentColor}
 .expense-chart .chart-inspection{position:absolute;inset:0;pointer-events:none;z-index:4}
 .expense-chart .selection-line{position:absolute;left:var(--selection-x);top:6.5%;bottom:14%;border-left:1px dashed currentColor}
 .expense-chart .chart-selection{position:absolute;bottom:100%;left:clamp(90px,var(--selection-x),calc(100% - 90px));transform:translateX(-50%);width:180px;max-width:95%;padding:8px;display:grid;gap:3px;background:var(--paper,var(--surface,#fff));color:var(--ink,#222);border:1px solid currentColor;border-radius:6px;min-height:0}
 .expense-filters{display:flex;flex-wrap:wrap;gap:6px;margin-top:10px}
 .expense-filters button{display:flex;align-items:center;gap:6px;min-width:0;padding:6px 8px}
 .expense-filters button[aria-pressed=false]{opacity:.5}
 .legend-swatch{display:inline-block;width:10px;height:10px;border-radius:2px;flex-shrink:0}
</style>
