import {test,expect} from '@playwright/test';
import {resumeQuestionnaireStep} from '../src/runtime/profile-flow';
import {dateLabel,displayProgress,mealGroup} from '../src/runtime/diary-model';
import {chartData,axisScale,periodCount,hourlyData,average,historyAverage,monthInitial} from '../src/runtime/history-model';
import type {HistoryPoint} from '../src/runtime/state';

test('progress and balance agree with the whole numbers visible on the diary',()=>{
  expect(displayProgress(42)).toBeNull();
  expect(displayProgress(42,0)).toBeNull();
  expect(displayProgress(0,2750)).toMatchObject({fraction:0,percentLabel:'0',difference:2750});
  expect(displayProgress(2,2750)).toMatchObject({percentLabel:'<1'});
  expect(displayProgress(2749.4,2750)).toMatchObject({percentLabel:'<100',difference:1,over:false});
  for(const actual of [2749.5,2750,2750.4]) {
    expect(displayProgress(actual,2750)).toMatchObject({fraction:1,percentLabel:'100',difference:0,over:false,label:'Цель достигнута'});
  }
  expect(displayProgress(2750.5,2750)).toMatchObject({fraction:1,percentLabel:'>100',difference:1,over:true});
  expect(displayProgress(3250,2750)).toMatchObject({fraction:1,percentLabel:'118',difference:500,over:true});
});

test('Russian relative and absolute labels cross year boundaries, meal spacing follows the configured day',()=>{
  const today='2026-01-01';
  expect(['2025-12-30','2025-12-31','2026-01-01','2026-01-02','2026-01-03'].map(d=>dateLabel(d,today))).toEqual(['Позавчера','Вчера','Сегодня','Завтра','Послезавтра']);
  expect(dateLabel('2026-12-27',today)).toBe('27 декабря');
  expect(dateLabel('2027-05-31',today)).toBe('31 мая 2027');
  const group=(local_time:string,boundary=240,within_day=true)=>mealGroup({local_time,within_day},boundary);
  expect(['03:59','04:00','11:59','12:00','16:59','17:00','23:59','00:00'].map(t=>group(t))).toEqual(['evening','morning','morning','midday','midday','evening','evening','evening']);
  expect(group('03:45',210)).toBe('morning');
  expect(group('03:15',210)).toBe('evening');
  expect(group('13:00',240,false)).toBe('unknown');
});

test('energy bars use recorded kcal, target history is independent of missing values and averages trust completed recorded days',()=>{
  const point=(date:string,kcal:number|null,target:number|null,weight:number|null=null,completeness='recorded',closed=true):HistoryPoint=>({
    day:date,date,start:date+'T04:00:00Z',actual:{kcal:kcal as number,protein:(kcal==null?null:12.6) as number,fat:(kcal==null?null:17) as number,carbs:(kcal==null?null:4) as number,weight},target:target==null?null:{kcal:target,protein:100,fat:100,carbs:200},estimate:null,completeness,closed,comparable:completeness==='recorded'&&kcal!==null
  });
  const points=[point('2026-12-01',220,2500,75),point('2026-12-02',null,2500,null,'missing'),point('2026-12-03',440,2800,76,'incomplete'),point('2026-12-04',0,2800,77,'complete')];
  const daily=chartData(points,4,'day','kcal');
  expect(daily.map(p=>p.value)).toEqual([220,null,440,0]);
  expect(daily.map(p=>p.target)).toEqual([2500,2500,2800,2800]);
  expect(daily[0].segments!.reduce((a,b)=>a+b,0)).toBeCloseTo(220,10);
  expect(daily[0].segments![0]/220).toBeCloseTo(50.4/219.4,10);
  expect(daily[2].incomplete).toBe(1);
  const weekly=chartData(points,4,'week','kcal')[0];
  expect(weekly.value).toBe(110);
  expect(weekly.included).toBe(2);
  expect(weekly.excluded).toBe(1);
  expect(historyAverage(points,'kcal')).toBe(110);
  expect(historyAverage(points,'weight')).toBe(76);
  const today=point('2026-12-05',120,2800,78,'recorded',false);
  const all=[...points,today];
  expect(historyAverage(all,'kcal')).toBe(110);
  expect(historyAverage(all,'weight')).toBe(76.5);
  expect(chartData(all,5,'day','kcal').at(-1)?.value).toBe(120);
  expect(chartData(all,5,'month','kcal')[0].value).toBe(110);
  expect(historyAverage([today],'kcal')).toBeNull();
  expect(historyAverage([points[2]],'kcal')).toBeNull();
  expect(historyAverage([{...points[0],comparable:false}],'kcal')).toBe(220);
  expect(Array.from({length:12},(_,i)=>monthInitial(2026*12+i))).toEqual([... 'ЯФМАМИИАСОНД']);
  expect(weekly.target).toBe(2650);
  expect(weekly.pairedActual).toBe(220);
  expect(weekly.missing).toBe(1);
  expect(chartData(points,4,'day','weight').at(-1)?.mean).toBe(76);
  for(const [values,metric] of [[[220,2800],'kcal'],[[75,76,77],'weight'],[[3000],'kcal'],[[75],'weight']] as const){
    const scale=axisScale([...values],metric);
    expect((scale.high-Math.max(...values))/(scale.high-scale.low)).toBeGreaterThanOrEqual(0.119999);
    expect(scale.ticks.length).toBeLessThanOrEqual(9);
    expect(scale.ticks.at(-1)).toBeCloseTo(scale.high);
  }
  expect(axisScale([75,76,77],'weight').ticks.every(Number.isFinite)).toBe(true);
  const smallWeightChange=axisScale([75,75.2,75.4],'weight');
  expect(smallWeightChange.low).toBeLessThan(75);
  expect(smallWeightChange.high).toBeGreaterThan(75.4);
  expect(smallWeightChange.high-smallWeightChange.low).toBeGreaterThanOrEqual(1);
  expect(smallWeightChange.high-smallWeightChange.low).toBeLessThanOrEqual(1.41);
  const year=Array.from({length:372},(_,i)=>{const d=new Date(Date.UTC(2024,2,1-i));return point(d.toISOString().slice(0,10),null,null);}).reverse();
  expect(periodCount(year,365)).toBe(366);
  expect(periodCount(year,30)).toBe(29);
});

test('hourly totals, calendar month buckets, and rolling weight means use their own scales',()=>{
  const actual=(kcal:number|null,weight:number|null)=>({kcal,protein:kcal===null?null:10,fat:kcal===null?null:5,carbs:kcal===null?null:30,weight});
  const points:HistoryPoint[]=Array.from({length:40},(_,i)=>{
    const date=new Date(Date.UTC(2026,0,i+1)).toISOString().slice(0,10);
    return {day:date,date,start:date+'T04:00:00Z',actual:actual(i+100,i+60),target:null,estimate:null,completeness:'recorded',comparable:false,closed:true};
  });
  const point=points.at(-1)!;
  point.intraday={start_minute:240,hours:{4:actual(100,null),8:actual(200,75)},untimed:actual(40,null)};
  const hourly=hourlyData(point,'kcal');
  expect(hourly).toHaveLength(24);
  expect(hourly[4].hourLabel).toBe('08:00–09:00');
  expect(hourly[8].value).toBe(200);
  expect(hourly[0].value).toBeNull();
  expect(hourlyData(point,'weight')[8].value).toBe(75);
  const monthly=chartData(points,40,'month','kcal');
  expect(monthly).toHaveLength(2);
  expect(monthly.map(p=>p.count)).toEqual([31,9]);
  expect(average(points.map(p=>p.actual.kcal))).toBe(119.5);
  expect(chartData(points,40,'day','weight',7).at(-1)?.mean).toBe(96);
  expect(chartData(points,40,'day','weight',30).at(-1)?.mean).toBe(84);
  expect(chartData(points,40,'month','weight',365).at(-1)?.mean).toBe(79.5);
});

test('volume basis preserves explicit nutrition without density; conversion uses a known density',async()=>{
  const {changeFoodUnit,total,nutritionDisplay}=await import('../src/runtime/state');
  const food={name:'Молоко',amount:250,unit:'g' as const,basis_amount:100,basis_unit:'g' as const,basis:{kcal:64.2,protein:3.3,fat:3.2,carbs:4.7}};
  const volume=changeFoodUnit(food,'ml');
  expect(volume.rebased).toBe(true);
  expect(volume.food.basis_unit).toBe('ml');
  for(const key of ['kcal','protein','fat','carbs'] as const) {
    expect(total(volume.food)[key]).toBeCloseTo(total(food)[key],10);
    expect(total({...volume.food,amount:500})[key]).toBeCloseTo(total(food)[key]*2,10);
  }
  const converted=changeFoodUnit({...food,density:1.04},'ml');
  expect(converted.rebased).toBe(false);
  expect(converted.food.basis_unit).toBe('g');
  expect(total(converted.food).kcal).toBeCloseTo(total(food).kcal*1.04,10);
  expect(nutritionDisplay(3.3)).toBe('3');
});


test('legacy questionnaire resumes missing answers before the final preview',()=>{
 const base={birth:'2000-01-01',goal:'maintain',zone:'Europe/Moscow'};
 expect(resumeQuestionnaireStep(8,base,true)).toBe(2);
 const body={...base,sex:'male',height:180,weight:75};
 expect(resumeQuestionnaireStep(7,body,true)).toBe(3);
 const full={...body,training:'none',training_duration:'none',everyday_routine:'seated_mobile'};
 expect(resumeQuestionnaireStep(7,full,true)).toBe(14);
 expect(resumeQuestionnaireStep(8,full,true)).toBe(8);
});
