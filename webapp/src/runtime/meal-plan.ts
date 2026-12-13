export type MealPeriod = {id:string; name:string; start:number; share:number};
export type MealPlan = {enabled:boolean; periods:MealPeriod[]};
export type MealAssignment = Pick<MealPeriod,'id'|'name'> & {time?:string};
export type SetupPreferences = {meal_enabled:boolean; weight:{enabled:boolean;hour:number;minute:number}};

export const defaultPreferences = ():SetupPreferences => ({
    meal_enabled:false, weight:{enabled:true,hour:8,minute:0}
});
export const clockText = (minute:number) =>
    String(Math.floor(minute/60)).padStart(2,'0') + ':' + String(minute%60).padStart(2,'0');
export const clockMinute = (clock:string) => {
    const [hour,minute] = clock.split(':').map(Number);
    return hour*60+minute;
};
export function orderedPeriods(periods:MealPeriod[],boundary:number) {
    return [...periods].sort((a,b)=>(a.start-boundary+1440)%1440-(b.start-boundary+1440)%1440);
}
export function localMeal(plan:MealPlan|undefined,zone:string|undefined,instant:Date) {
    if(!plan?.enabled)return '';
    const clock=new Intl.DateTimeFormat('en-GB',{timeZone:zone,hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).format(instant);
    const periods=orderedPeriods(plan.periods,0);
    return ([...periods].reverse().find(p=>p.start<=clockMinute(clock)) || periods.at(-1))?.id || '';
}

export function calorieBudgets(periods:MealPeriod[], total:number) {
    const values=periods.map(period=>{
        const exact=total*period.share/100;
        return {id:period.id, whole:Math.floor(exact), fraction:exact%1};
    });
    let remainder=total-values.reduce((sum,value)=>sum+value.whole,0);
    for(const value of [...values].sort((a,b)=>b.fraction-a.fraction)){
        if(remainder<=0)break;
        value.whole++;remainder--;
    }
    return Object.fromEntries(values.map(value=>[value.id,value.whole]));
}
