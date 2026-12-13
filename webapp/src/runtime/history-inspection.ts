import type {HistoryPoint} from './state';
import {chartData,hourlyData} from './history-model';
    import {writable} from 'svelte/store';
    import {isPeriod,type Period} from './history-model';
    const preferenceKey='nutrium.historyPeriods';
    function initialPreferences():Record<'kcal'|'weight',Period>{
        try{
            const saved=JSON.parse(localStorage.getItem(preferenceKey)||'{}');
            return {kcal:isPeriod(saved.kcal)?saved.kcal:7,weight:isPeriod(saved.weight)&&saved.weight!==1?saved.weight:7};
        }catch{return {kcal:7,weight:7};}
    }
    export const historyPreferences=writable(initialPreferences());
export type HistoryGroup=ReturnType<typeof chartData>[number]&{index:number;hourLabel?:string};
    const monthIndex=(day:string)=>Number(day.slice(0,4))*12+Number(day.slice(5,7))-1;
    export function buildHistoryGroups(points:HistoryPoint[],period:Period,metric:'kcal'|'weight',start:number,end:number):HistoryGroup[]{
        if(period===1){
            const result:HistoryGroup[]=[];
            for(let i=Math.floor(start/24);i<Math.min(points.length,Math.ceil(end/24));i++){
                for(const [hour,group] of hourlyData(points[i],metric).entries())result.push({...group,index:i*24+hour});
            }
            return result;
        }
        const groups=chartData(points,points.length,period===365?'month':'day',metric,period);
        return groups.map((group,i)=>({...group,index:period===365?monthIndex(group.date):i})).filter(p=>p.index>=start&&p.index<end);
    }

/** Maps a design's actual geometry to the stable observation slot. */
export function historySlot(localX:number,width:number,count:number,scrollLeft:number,start:number,end:number){
    const local=Math.max(0,Math.min(width-.001,localX));
    return Math.max(start,Math.min(end-1,start+Math.floor((scrollLeft+local)/(width/count))));
}
// Measure the rendered chunk, not clientWidth * hundreds of pages. Fractional
// CSS pixels otherwise accumulate into a different selected hour on long histories.
export function historyChunkCenter(scroller:HTMLElement,index:number,count:number,start:number,end:number){
    const track=scroller.querySelector('.history-scroll-track');
    const chunkIndex=Math.floor((index-start)/count);
    const chunk=track?.children[chunkIndex]?.getBoundingClientRect();
    const size=Math.min(count,Math.max(count,end-start)-chunkIndex*count);
    return chunk&&size>0?chunk.left+(index-start-chunkIndex*count+.5)*chunk.width/size:scroller.getBoundingClientRect().left+(index-start+.5)*scroller.getBoundingClientRect().width/count-scroller.scrollLeft;
}
export function historyChunkSlot(scroller:HTMLElement,clientX:number,count:number,start:number,end:number){
    const track=scroller.querySelector('.history-scroll-track');
    if(!track?.children.length)return historySlot(clientX-scroller.getBoundingClientRect().left,scroller.getBoundingClientRect().width,count,scroller.scrollLeft,start,end);
    // Binary search actual chunk edges. The slot is then local to that chunk.
    let low=0,high=track.children.length-1;
    while(low<high){const mid=Math.floor((low+high)/2);if(clientX<track.children[mid].getBoundingClientRect().right)high=mid;else low=mid+1;}
    const chunk=track.children[low].getBoundingClientRect();
    const base=start+low*count;
    const size=Math.min(count,Math.max(count,end-start)-low*count);
    return historySlot(clientX-chunk.left,chunk.width,size,0,base,end);
}
export function inspectHistoryGroup<T extends {start:string}>(groups:ReadonlyMap<number,T>,index:number,previous:T|undefined,toggle:boolean){
    const group=groups.get(index);
    return !group||toggle&&previous?.start===group.start?null:group;
}
export const historyGesture={holdMs:350,panThreshold:8,verticalThreshold:12} as const;

export function setHistoryPeriod(metric:'kcal'|'weight',period:Period){
    historyPreferences.update(old=>{
        const updated={...old,[metric]:period};
        try{localStorage.setItem(preferenceKey,JSON.stringify(updated));}catch{}
        return updated;
    });
}
