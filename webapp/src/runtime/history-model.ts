import type { HistoryActual, HistoryPoint, Nutrition } from './state';
export type Metric = keyof Nutrition | 'weight';
export type Resolution = 'day' | 'week' | 'month';
export type Period = 1 | 7 | 30 | 365;
export const periods = [[1,'Д','День','день'],[7,'Н','Неделя','неделю'],[30,'М','Месяц','месяц'],[365,'Г','Год','год']] as const;
export const isPeriod = (value:unknown):value is Period => periods.some(([period])=>period===value);
export const average = (values: (number | null | undefined)[]) => {
  const valid = values.filter((x): x is number => x != null);
  return valid.length ? valid.reduce((a,b)=>a+b,0)/valid.length : null;
};
/** Descriptive nutrition averages trust recorded closed days unless explicitly incomplete.
 * Adaptive/target-comparison eligibility is intentionally not used here. */
export function nutritionAverageEligible(point:HistoryPoint){
  return point.closed&&point.completeness!=='incomplete'&&point.actual.kcal!==null;
}
export function historyAverage(points:HistoryPoint[],metric:Metric){
  return average((metric==='weight'?points:points.filter(nutritionAverageEligible)).map(p=>p.actual[metric]));
}
export function monthInitial(index:number){
  return 'ЯФМАМИИАСОНД'[((index%12)+12)%12];
}
/** Month-based selections end at the current logical diary day, including leap years. */
export function periodCount(points:{date:string}[],period:number,endIndex=points.length) {
  if(period<=7||!endIndex)return Math.min(period,endIndex);
  const months=period===30?1:period===183?6:12;
  const [year,month,day]=points[endIndex-1].date.split('-').map(Number);
  const cutoff=new Date(Date.UTC(year,month-1-months,1));
  const lastDay=new Date(Date.UTC(cutoff.getUTCFullYear(),cutoff.getUTCMonth()+1,0)).getUTCDate();
  cutoff.setUTCDate(Math.min(day,lastDay));
  const label=cutoff.toISOString().slice(0,10);
  let index=endIndex-1;
  while(index>=0&&points[index].date>label)index--;
  return endIndex-index-1;
}
export function chartData(points:HistoryPoint[],period:number,resolution:Resolution,metric:Metric,meanPeriod:number=7) {
  const visible = period ? points.slice(-period) : points;
  const groups = new Map<string,{points:HistoryPoint[];endIndex:number}>();
  for (const [i,point] of visible.entries()) {
    let key=point.start;
    if(resolution==='month')key=point.date.slice(0,7);
    if(resolution==='week'){
      const d=new Date(point.date+'T12:00:00Z');
      d.setUTCDate(d.getUTCDate()-(d.getUTCDay()+6)%7);
      key=d.toISOString().slice(0,10);
    }
    const endIndex=points.length-visible.length+i+1;
    const group=groups.get(key);
    if(group){group.points.push(point);group.endIndex=endIndex;}
    else groups.set(key,{points:[point],endIndex});
  }
  return [...groups.values()].map(({points:group,endIndex})=>{
    const measurements=metric==='weight'
      ?points.slice(endIndex-periodCount(points,meanPeriod,endIndex),endIndex).map(p=>p.actual.weight).filter(v=>v!=null)
      :[];
    const paired=metric==='weight'?[]:group.filter(p=>p.comparable&&p.target&&p.actual[metric]!=null);
    const actual=group.filter(p=>p.actual.kcal!=null&&(resolution==='day'||nutritionAverageEligible(p)));
    const protein=average(actual.map(p=>p.actual.protein));
    const fat=average(actual.map(p=>p.actual.fat));
    const carbs=average(actual.map(p=>p.actual.carbs));
    const macroEnergy=[4*(protein??0),9*(fat??0),4*(carbs??0)];
    const energy=macroEnergy.reduce((a,b)=>a+b,0);
    const kcal=average(actual.map(p=>p.actual.kcal));
    return {
      start:group[0].start,date:group[0].date,end:group[group.length-1].date,value:metric==='weight'?average(group.map(p=>p.actual.weight)):average(actual.map(p=>p.actual[metric])),
      target:metric==='weight'?null:average(group.map(p=>p.target?.[metric])),
      pairedActual:average(paired.map(p=>p.actual[metric])),
      pairedTarget:metric==='weight'?null:average(paired.map(p=>p.target?.[metric])),
      nutrition:{kcal,protein,fat,carbs},
      segments:energy>0&&kcal!==null?macroEnergy.map(v=>v/energy*kcal):null,
      mean:metric==='weight'&&measurements.length>=3?average(measurements):null,
      incomplete:group.filter(p=>p.completeness==='incomplete').length,
      unfinished:group.filter(p=>!p.closed).length,
      excluded:group.filter(p=>p.actual.kcal!==null&&!nutritionAverageEligible(p)).length,
      included:group.filter(nutritionAverageEligible).length,
      missing:group.filter(p=>p.actual[metric]==null).length,
      count:group.length,pairedCount:paired.length,
    };
  });
}
const emptyActual:HistoryActual={kcal:null,protein:null,fat:null,carbs:null,weight:null};
export function hourLabel(startMinute:number,hour:number){
  const minute=(startMinute+hour*60)%1440;
  return String(Math.floor(minute/60)).padStart(2,'0')+':'+String(minute%60).padStart(2,'0');
}
/** Only entries with known times appear in a slot. Untimed records remain in the daily total. */
export function hourlyData(point:HistoryPoint,metric:Metric){
  const startMinute=point.intraday?.start_minute??0;
  const slots=Array.from({length:24},(_,hour)=>({
    ...point,start:point.start+':'+hour,actual:point.intraday?.hours[hour]??emptyActual,
    target:null,comparable:false,
  }));
  return chartData(slots,24,'day',metric,1).map((group,hour)=>({
    ...group,hourLabel:hourLabel(startMinute,hour)+'–'+hourLabel(startMinute,hour+1),
  }));
}
export function axisScale(values:number[],metric:Metric) {
  const weight=metric==='weight'&&values.length>0;
  const smallest=weight?Math.min(...values):0;
  const largest=Math.max(smallest,...values);
  const span=largest-smallest;
  // Give small weight changes room to show without magnifying tiny fluctuations
  // to the full height. Keep a minimum one-kilogram span around the midpoint.
  const weightPadding=Math.max((1-span)/2,span*0.16);
  const minimum=weight?Math.max(0,smallest-weightPadding):0;
  const maximum=weight?largest:Math.max(1,largest);
  const range=weight?Math.max(1,maximum-minimum+weightPadding):maximum;
  // Keep the highest observation, target and moving mean away from the top
  // grid line. Choose a readable rounded scale rather than adding a fixed
  // number of calories or kilograms; retain the scale over the full history.
  const magnitude=10**Math.floor(Math.log10(range/5));
  const minStep=weight?0.2:1;
  const increments=weight?[1,2,5]:[1,2,2.5,5];
  const steps=[...new Set([0.1,1,10].flatMap(power=>increments.map(v=>Math.max(minStep,v*power*magnitude))))];
  const candidates=steps.map(step=>{
    const low=Math.floor(minimum/step)*step;
    const top=Math.max(low+(maximum-low)/0.88,weight?largest+weightPadding:maximum);
    const high=Math.ceil(top/step)*step;
    const count=Math.round((high-low)/step);
    const headroom=(high-maximum)/(high-low);
    const score=Math.abs(headroom-0.13)+0.05*Math.abs(count-5)+Math.max(0,count-8)+Math.max(0,3-count);
    return {low,high,step,count,score};
  });
  const {low,high,step,count}=candidates.reduce((best,c)=>c.score<best.score?c:best);
  return {low,high,ticks:Array.from({length:count+1},(_,i)=>Number((low+i*step).toPrecision(12)))};
}
