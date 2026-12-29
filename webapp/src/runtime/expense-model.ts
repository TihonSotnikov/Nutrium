import {axisScale} from './history-model';
export type Cost={reported:number;estimated:number;unknown:number;estimated_count:number;calls:number;failed:number;pending:number;median_ms:number|null};
export type Bucket=Cost&{date:string;hour:number;provider:string};
export type Expenses={zone:string;from_date:string;today:string;cutoff:string;buckets:Bucket[];providers:string[]};
export type ExpenseDay={date:string;start:string;hours:Bucket[][]};
export type ExpenseGroup={start:string;date:string;end:string;index:number;value:number;segments:number[];costs:Cost[];unknown:number;estimated:number;estimated_count:number;calls:number;hourLabel?:string};
export const providerName=(id:string)=>({polza:'Polza',nodul:'Nodul',routerai:'RouterAI'} as Record<string,string>)[id]||id;
const palette=['#7794d8','#dfaa56','#79b692','#ae83c5','#a0aaa4'];
export function providerColor(id:string){return palette[({polza:0,nodul:1,routerai:2} as Record<string,number>)[id]??3];}
export function rub(v:number|null|undefined){return v==null?'—':v.toLocaleString('ru-RU',{minimumFractionDigits:2,maximumFractionDigits:2});}
export function confirmedCost(cost:Pick<Cost,'reported'|'calls'|'unknown'>){return cost.calls>0&&cost.calls===cost.unknown?null:cost.reported;}
export function confirmedText(cost:Pick<Cost,'reported'|'calls'|'unknown'>){const value=confirmedCost(cost);return value===null?'Нет данных':rub(value)+' ₽';}
export function uncertainText(cost:Pick<Cost,'unknown'|'estimated'|'estimated_count'>){return `Без подтверждённой стоимости: ${cost.unknown}`+(cost.estimated_count?` · оценка ${rub(cost.estimated)} ₽ (попыток — ${cost.estimated_count})`:'')+(cost.unknown>cost.estimated_count?` · без оценки: ${cost.unknown-cost.estimated_count}`:'');}
export function expenseDays(data:Expenses):ExpenseDay[]{
 const result:ExpenseDay[]=[];const byDate=new Map<string,ExpenseDay>();
 for(let t=Date.parse(data.from_date+'T00:00:00Z');t<=Date.parse(data.today+'T00:00:00Z');t+=86400000){const date=new Date(t).toISOString().slice(0,10),day={date,start:date,hours:Array.from({length:24},()=>[] as Bucket[])};result.push(day);byDate.set(date,day);}
 for(const row of data.buckets)byDate.get(row.date)?.hours[row.hour]?.push(row);
 return result;
}
export function aggregateCosts(rows:Cost[]):Cost{return rows.reduce((a,b)=>({...a,reported:a.reported+b.reported,estimated:a.estimated+b.estimated,unknown:a.unknown+b.unknown,estimated_count:a.estimated_count+b.estimated_count,calls:a.calls+b.calls,failed:a.failed+b.failed,pending:a.pending+b.pending}),{reported:0,estimated:0,unknown:0,estimated_count:0,calls:0,failed:0,pending:0,median_ms:null} as Cost);}
export function groups(points:ExpenseDay[],period:number,providers:string[]):ExpenseGroup[]{
 const result:ExpenseGroup[]=[];
 const make=(days:ExpenseDay[],rows:Bucket[],index:number,hour?:number)=>{const selected=rows.filter(b=>providers.includes(b.provider));const total=aggregateCosts(selected);const date=days[0].date,end=days.at(-1)!.date;const costs=providers.map(p=>aggregateCosts(selected.filter(b=>b.provider===p)));return {start:date+(hour===undefined?'':':'+hour),date,end,index,value:total.reported,unknown:total.unknown,estimated:total.estimated,estimated_count:total.estimated_count,calls:total.calls,costs,segments:costs.map(c=>c.reported),...(hour===undefined?{}:{hourLabel:String(hour).padStart(2,'0')+':00–'+String((hour+1)%24).padStart(2,'0')+':00'})};};
 if(period===365){const months=new Map<string,ExpenseDay[]>();for(const p of points){const m=p.date.slice(0,7);months.set(m,[...(months.get(m)||[]),p]);}for(const [m,days] of months){const [y,n]=m.split('-').map(Number);result.push(make(days,days.flatMap(d=>d.hours.flat()),y*12+n-1));}}
 else for(const [i,p] of points.entries()){if(period===1)p.hours.forEach((rows,h)=>result.push(make([p],rows,i*24+h,h)));else result.push(make([p],p.hours.flat(),i));}
 return result;
}
export function costScale(values:number[]){const largest=Math.max(0,...values);const factor=largest>0&&largest<10?100:1;const scale=axisScale(values.map(v=>v*factor),'kcal');return {low:scale.low/factor,high:scale.high/factor,ticks:scale.ticks.map(v=>v/factor)};}
