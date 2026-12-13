<script lang="ts">
 import {metrics} from './copy';
 import {total,round,type Food,type Nutrition} from './state';
 export let food:Food;
 export let changed:(food:Food)=>void;
 const units=[['g','г'],['ml','мл'],['serving','порции']] as const;
 const display=(v:number|null|undefined)=>v!=null&&Number.isFinite(v)?String(v).replace('.',','):'';
 const numeric=(v:string)=>/^(?:\d+(?:[.,]\d*)?|[.,]\d+)$/.test(v.trim())?Number(v.replace(',','.')):NaN;
 let name=food.name,basisAmount=display(food.basis_amount),amount=display(food.amount);
 let basisUnit=food.basis_unit,unit=food.unit;
 let mass=display(food.serving_mass),density=display(food.density);
 let values=Object.fromEntries(metrics.map(([key])=>[key,display(food.basis[key])])) as Record<keyof Nutrition,string>;
 function update(){
  changed({...food,name,amount:numeric(amount),unit,basis_amount:numeric(basisAmount),basis_unit:basisUnit,
   serving_mass:mass.trim()?numeric(mass):null,density:density.trim()?numeric(density):null,
   basis:Object.fromEntries(metrics.map(([key])=>[key,numeric(values[key])])) as Nutrition});
 }
 function chooseBasis(next:Food['unit']){
  const previous=basisUnit;basisUnit=next;
  if(!amount.trim()&&unit===previous)unit=next;
  update();
 }
 function calculate(f:Food){
  try{const n=total(f);return f.amount>0&&f.basis_amount>0&&Object.values(n).every(v=>Number.isFinite(v)&&v>=0)?n:null;}catch{return null;}
 }
 $: result=calculate(food);
 $: needMass=unit!==basisUnit&&(unit==='serving'||basisUnit==='serving');
 $: needDensity=unit!==basisUnit&&(unit==='ml'||basisUnit==='ml');
</script>
<div class="stack manual-food-fields">
 <label>Название<input maxlength="120" value={name} on:input={e=>{name=e.currentTarget.value;update();}}/></label>
 <section class="stack" aria-label="Пищевая ценность">
  <h3>Пищевая ценность</h3>
  <div class="manual-quantity">
   <span>На</span><input aria-label="Количество для пищевой ценности" inputmode="decimal" value={basisAmount} on:input={e=>{basisAmount=e.currentTarget.value;update();}}/>
   <select aria-label="Единица пищевой ценности" value={basisUnit} on:change={e=>chooseBasis(e.currentTarget.value as Food['unit'])}>{#each units as [id,label]}<option value={id}>{label}</option>{/each}</select>
  </div>
  {#each metrics as [key,label,unit]}
   <label class="basis-row"><span>{label}, {unit}</span><input aria-label={label+', '+unit} inputmode="decimal" value={values[key]} on:input={e=>{values[key]=e.currentTarget.value;update();}}/></label>
  {/each}
 </section>
 <section class="stack" aria-label="Съеденное количество">
  <h3>Съеденное количество</h3>
  <div class="manual-quantity consumed">
   <input aria-label="Количество" inputmode="decimal" value={amount} on:input={e=>{amount=e.currentTarget.value;update();}}/>
   <select aria-label="Единица" value={unit} on:change={e=>{unit=e.currentTarget.value as Food['unit'];update();}}>{#each units as [id,label]}<option value={id}>{label}</option>{/each}</select>
  </div>
  {#if needMass}<label>Вес одной порции, г<input inputmode="decimal" value={mass} on:input={e=>{mass=e.currentTarget.value;update();}}/></label>{/if}
  {#if needDensity}<label>Плотность, г/мл<input inputmode="decimal" value={density} on:input={e=>{density=e.currentTarget.value;update();}}/></label>{/if}
  {#if needMass||needDensity}<small>Для пересчёта между разными единицами укажите {needMass&&needDensity?'вес порции и плотность':needMass?'вес порции':'плотность'}.</small>{/if}
 </section>
 <section class="stack manual-total" aria-label="Итог для съеденного количества">
  <h3>Итого для съеденного количества</h3>
  <div class="manual-kcal" data-manual-total="kcal">{result?round(result.kcal):'—'} <small>ккал</small></div>
  <div class="manual-macros">{#each metrics.slice(1) as [key,label,unit]}<div><small>{label}</small><strong data-manual-total={key}>{result?round(result[key]):'—'} {unit}</strong></div>{/each}</div>
 </section>
</div>
<style>
 .manual-food-fields section{min-width:0;border-top:1px solid var(--line,#aaa6);padding-top:12px;margin-top:8px}
 .manual-food-fields h3{margin:0}
 .manual-quantity{display:grid;grid-template-columns:auto minmax(0,1fr) minmax(0,1fr);align-items:center;gap:8px}
 .manual-quantity.consumed{grid-template-columns:minmax(0,1fr) minmax(0,1fr)}
 .manual-quantity input,.manual-quantity select{width:100%;min-width:0;box-sizing:border-box}
 .manual-macros{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px}
 .manual-macros>div{display:grid;gap:3px;overflow-wrap:anywhere}
 .manual-kcal{font-size:1.55rem;font-weight:700}
</style>
