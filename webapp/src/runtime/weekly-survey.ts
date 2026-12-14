export type SurveyOption={id:string;label:string};
export type SurveyAnswers=Record<string,any>;
type Predicate={field:string;values:(string|boolean)[];row?:string;matrix?:boolean;count?:number};
export type SurveyQuestion={section:number;id:string;prompt:string;kind:'single'|'multi'|'matrix'|'text'|'rank';options:SurveyOption[];when:Predicate[][];optional:boolean;detail:boolean;exclusive:string[];limit:number|null;rows:SurveyOption[];row_source:{field:string;value:string}|null;option_source:string|null;extra_options:SurveyOption[]};
export const SURVEY_CONFLICT="Опрос изменён в другом окне. Откройте его заново.";
export type SurveyState={version:number;revision:number;offer:boolean;sections:string[];questions:SurveyQuestion[];draft:SurveyAnswers;started:boolean};
function matches(test:Predicate,answers:SurveyAnswers){
 let value=answers[test.field];
 if(test.row)value=value?.[test.row];
 if(test.matrix)value=Object.values(value||{});
 if(test.count!==undefined)return Array.isArray(value)&&value.length>=test.count;
 return Array.isArray(value)?value.some(v=>test.values.includes(v)):test.values.includes(value);
}
export function optionsFor(q:SurveyQuestion,a:SurveyAnswers){return [...q.options.filter(o=>!q.option_source||a[q.option_source]?.includes(o.id)),...q.extra_options];}
export function rowsFor(q:SurveyQuestion,a:SurveyAnswers){return q.rows.filter(r=>!q.row_source||a[q.row_source.field]?.[r.id]===q.row_source.value);}
export function applicableQuestions(questions:SurveyQuestion[],answers:SurveyAnswers){
 const active:SurveyAnswers={_android:answers._android};
 return questions.filter(q=>{
  if(q.when.length&&!q.when.some(group=>group.every(p=>matches(p,active))))return false;
  active[q.id]=answers[q.id];return true;
 });
}
export function answered(q:SurveyQuestion,a:SurveyAnswers){
 const v=a[q.id];
 if(q.kind==='matrix')return q.optional||rowsFor(q,a).every(r=>typeof v?.[r.id]==='string');
 if(q.kind==='single')return optionsFor(q,a).some(o=>o.id===v);
 if(q.kind==='rank')return Array.isArray(v)&&(v.length===1&&v[0]==='unknown'||v.length===q.options.length&&new Set(v).size===v.length&&v.every(id=>q.options.some(o=>o.id===id)));
 if(q.kind==='multi')return Array.isArray(v)&&v.length>0;
 return typeof v==='string'&&v.trim().length>0;
}
export function surveyStarted(a:SurveyAnswers){return Object.keys(a).some(k=>!k.startsWith('_')&&k!=='details')||Object.keys(a.details||{}).length>0;}
