import {readonly,writable} from 'svelte/store';
import {api} from './state';
import {profileRestricted, type Profile} from './profile-flow';
export type GoalEstimate={date:string;pace:number;weight:number};
export function createGoalEstimate(){
    const estimate=writable<GoalEstimate|null>(null);
    const estimateError=writable('');let timer:ReturnType<typeof setTimeout>;let generation=0;
    function updateEstimate(p:Profile, currentStep:number){
        const seq=++generation;clearTimeout(timer);estimate.set(null);estimateError.set('');
        if(profileRestricted(p)||![0,2,11].includes(currentStep)||p.goal==='maintain'||!p.goal_weight||!p.weight)return;
        const weight=Number(String(p.weight).replace(',','.')), target=Number(String(p.goal_weight).replace(',','.'));
        if(!Number.isFinite(weight)||!Number.isFinite(target)||weight<=0||target<=0)return;
        timer=setTimeout(async()=>{try{const result=await api<GoalEstimate|null>('goal_estimate',{profile:{goal:p.goal,weight,goal_weight:target,goal_months:p.goal_months||6,zone:p.zone,birth:p.birth||null,risk:p.risk||null,circumstance_answer:p.circumstance_answer||null}});if(seq===generation)estimate.set(result);}catch(e){if(seq===generation)estimateError.set((e as Error).message);}},180);
    }
    function destroy(){clearTimeout(timer);++generation;}
    return {estimate:readonly(estimate),error:readonly(estimateError),update:updateEstimate,destroy};
}
