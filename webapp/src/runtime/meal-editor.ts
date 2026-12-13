import {clockText,clockMinute,orderedPeriods,type MealPeriod,type MealPlan} from './meal-plan';
import {get,readonly,writable} from 'svelte/store';
import {perform} from './state';
export type MealPeriodEditor={id:string|null;name:string;start:string;end:string};
const span=(start:number,end:number)=>(end-start+1440)%1440;
export function periodDuration(periods:MealPeriod[],i:number){return span(periods[i].start,periods[(i+1)%periods.length].start)||1440;}
export function openMealPeriodEditor(periods:MealPeriod[],index:number):MealPeriodEditor{
    const period=periods[index],next=periods[(index+1)%periods.length];
    if(period)return {id:period.id,name:period.name,start:clockText(period.start),end:clockText(next.start)};
    const longest=periods.reduce((best,p,i)=>periodDuration(periods,i)>periodDuration(periods,best)?i:best,0);
    return {id:null,name:'',start:clockText((periods[longest].start+Math.floor(periodDuration(periods,longest)/2))%1440),
        end:clockText(periods[(longest+1)%periods.length].start)};
}
export function applyMealPeriod(periods:MealPeriod[],boundary:number,editor:MealPeriodEditor):{periods:MealPeriod[]}|{error:string} {
        const {id,name,start,end}=editor;
        const begins=clockMinute(start), ends=clockMinute(end);
        const copy=periods.map(period=>({...period}));
        const index=copy.findIndex(period=>period.id===id);
        const adding=index<0;
        if(!name.trim()||!start||!end||((adding||copy.length>1)&&begins===ends)){
            return {error:'Введите название и проверьте время.'};
        }
        if(copy.length===1){
            if(adding){
                copy[0].start=ends;
                copy[0].share=50;
                copy.push({id:crypto.randomUUID(),name:name.trim(),start:begins,share:50});
            }else if(begins===ends){
                copy[0]={...copy[0],name:name.trim(),start:begins};
            }else{
                return {error:'Один приём пищи занимает весь день.'};
            }
        }else{
            const previous=adding
                ?copy.findIndex((period,i)=>span(period.start,begins)<periodDuration(periods,i))
                :(index+copy.length-1)%copy.length;
            const following=((adding?previous:index)+1)%copy.length;
            const origin=copy[previous].start;
            const limit=span(origin,copy[(following+1)%copy.length].start)||1440;
            if((adding||copy.length>2)&&
               !(span(origin,begins)>0&&span(origin,begins)<span(origin,ends)&&span(origin,ends)<limit)){
                return {error:'Оставьте время для соседних приёмов пищи.'};
            }
            copy[following].start=ends;
            if(adding){
                const share=Math.floor(copy[previous].share/2);
                copy[previous].share-=share;
                copy.push({id:crypto.randomUUID(),name:name.trim(),start:begins,share});
            }else copy[index]={...copy[index],name:name.trim(),start:begins};
        }
        return {periods:orderedPeriods(copy,boundary)};
    }

export function removeMealPeriod(periods:MealPeriod[],id:string){
    const index=periods.findIndex(period=>period.id===id);
    if(index<0||periods.length===1)return periods;
    const previous=periods[(index+periods.length-1)%periods.length];
    return periods.filter(period=>period.id!==id).map(period=>
        period.id===previous.id?{...period,share:period.share+periods[index].share}:period);
}
export function equalMealShares(periods:MealPeriod[]){
    const count=periods.length;
    return periods.map((period,index)=>({...period,share:Math.floor(100/count)+(index<100%count?1:0)}));
}
export function matchingMealPeriods(periods:MealPeriod[],defaults:MealPeriod[]){
    return periods.length===defaults.length&&periods.every(p=>defaults.some(d=>d.id===p.id));
}
export function resetMealShares(periods:MealPeriod[],defaults:MealPeriod[]){
    return matchingMealPeriods(periods,defaults)?periods.map(p=>({...p,share:defaults.find(d=>d.id===p.id)!.share})):equalMealShares(periods);
}
export function mealPeriodsChanged(periods:MealPeriod[],saved:MealPeriod[]){
    return periods.length!==saved.length||periods.some((p,i)=>p.id!==saved[i].id||p.name!==saved[i].name||p.start!==saved[i].start||p.share!==saved[i].share);
}
export function setMealShare(periods:MealPeriod[],id:string,value:number){
    return periods.map(row=>row.id===id?{...row,share:Math.max(0,Math.min(100,value||0))}:row);
}


/** Shared meal settings workflow; geometry and scroll restoration belong to the renderer. */
export type MealSettingsPage='root'|'schedule'|'distribution';
export type MealEditorNavigation='root-open'|'root-return'|'editor-open'|'editor-close';
export function createMealSettingsEditor(options:{
    initial:()=>MealPlan;defaults:()=>MealPlan;boundary:()=>number;busy:()=>boolean;
    save:(value:MealPlan)=>Promise<void>;saveLayout:(enabled:boolean)=>Promise<unknown>;
    confirm:(title:string,description:string,label:string,run:()=>void|Promise<void>)=>void;
    navigate?:(event:MealEditorNavigation)=>void;
}){
    const page=writable<MealSettingsPage>('root');
    const pendingLayout=writable<boolean|null>(null);
    const periods=writable(orderedPeriods(options.initial().periods,options.boundary()));
    const editor=writable<MealPeriodEditor|null>(null);
    const error=writable('');
    let editorOriginal='';
    const savedPeriods=()=>orderedPeriods(options.initial().periods,options.boundary());
    const changed=(values:MealPeriod[],initial:MealPlan,boundary:number)=>mealPeriodsChanged(values,orderedPeriods(initial.periods,boundary));
    const dirty=(values:MealPeriod[],current:MealPeriodEditor|null,initial:MealPlan,boundary:number)=>changed(values,initial,boundary)||!!current&&JSON.stringify(current)!==editorOriginal;
    function openPage(next:Exclude<MealSettingsPage,'root'>){
        if(options.busy())return;
        periods.set(savedPeriods());page.set(next);error.set('');options.navigate?.('root-open');
    }
    function root(){page.set('root');error.set('');options.navigate?.('root-return');}
    async function setLayout(enabled:boolean){
        if(options.busy()||get(pendingLayout)!==null||enabled===options.initial().enabled)return;
        pendingLayout.set(enabled);
        try{await options.saveLayout(enabled);}
        finally{pendingLayout.set(null);}
    }
    function open(index:number){
        if(options.busy())return;
        error.set('');const value=openMealPeriodEditor(get(periods),index);
        editorOriginal=JSON.stringify(value);editor.set(value);options.navigate?.('editor-open');
    }
    function closeEditor(){editor.set(null);error.set('');options.navigate?.('editor-close');}
    function apply(){
        const current=get(editor);if(!current)return;
        const result=applyMealPeriod(get(periods),options.boundary(),current);
        if('error' in result){error.set(result.error);return;}
        periods.set(result.periods);closeEditor();
    }
    function discard(run:()=>void){options.confirm('Выйти без сохранения?','Изменения не будут сохранены.','Выйти',run);}
    function back(){
        const current=get(editor);
        if(current){if(JSON.stringify(current)!==editorOriginal)discard(closeEditor);else closeEditor();return true;}
        if(get(page)==='root')return false;
        const leave=()=>{periods.set(savedPeriods());root();};
        if(changed(get(periods),options.initial(),options.boundary()))discard(leave);else leave();
        return true;
    }
    function saved(){periods.set(savedPeriods());root();}
    function remove(){
        const current=get(editor);
        if(!current?.id||get(periods).length<=1)return;
        options.confirm('Удалить приём пищи?','Его интервал и доля калорий перейдут к предыдущему приёму. Записи в дневнике сохранятся.','Удалить',()=>{
            periods.update(values=>removeMealPeriod(values,current.id!));closeEditor();
        });
    }
    function equal(){periods.update(equalMealShares);}
    function resetDefaults(){
        options.confirm('Восстановить настройки по умолчанию?','Расписание и распределение калорий вернутся к стандартным значениям. Вид дневника сохранится.','Восстановить',()=>options.save({enabled:options.initial().enabled,periods:options.defaults().periods.map(p=>({...p}))}));
    }
    function resetShares(){periods.update(values=>resetMealShares(values,options.defaults().periods));}
    function share(period:MealPeriod,value:number){periods.update(values=>setMealShare(values,period.id,value));}
    function saveCurrent(){
        const values=get(periods);
        if(options.busy()||!changed(values,options.initial(),options.boundary())||values.reduce((sum,p)=>sum+p.share,0)!==100||values.some(p=>!Number.isInteger(p.share)))return;
        return perform(()=>options.save({enabled:options.initial().enabled,periods:values}));
    }
    return {page:readonly(page),pendingLayout:readonly(pendingLayout),periods:readonly(periods),editor,error:readonly(error),
        changed,dirty,openPage,setLayout,open,apply,back,saved,remove,equal,resetDefaults,resetShares,share,saveCurrent};
}
export function mealEditorTitle(page:MealSettingsPage,editor:MealPeriodEditor|null){
    return editor?(editor.id?'Редактирование приёма пищи':'Новый приём пищи'):page==='schedule'?'Расписание':page==='distribution'?'Распределение калорий':'Приёмы пищи';
}
