<script module lang="ts">
 export type Resource={total:number;available:number};
 export type SystemStatus={checked_at:string;version:string;oldest_ready_seconds:number;oldest_expired_lease_seconds?:number;host:null|{observed_at:string;services:Record<string,string>;memory:Resource|null;disk:Resource|null;backup_at:string|null}};
</script>
<script lang="ts">
 export let status:SystemStatus;
 const names={miniapp:'Mini App',bot:'Telegram-бот',database:'База данных',worker:'Фоновый обработчик'};
 const labels:Record<string,string>={healthy:'Пройдена',unhealthy:'Не пройдена',starting:'Запуск',stopped:'Остановлен',unknown:'Неизвестно'};
 const time=(value:string)=>new Date(value).toLocaleString('ru-RU',{dateStyle:'short',timeStyle:'short'});
 const size=(value:number)=>value>=1024**3?(value/1024**3).toLocaleString('ru-RU',{maximumFractionDigits:1})+' ГиБ':Math.round(value/1024**2).toLocaleString('ru-RU')+' МиБ';
</script>

<div class="panel stack">
 <h2>Состояние системы</h2>
 <small>Проверено: {time(status.checked_at)}</small>
 <div class="row spread"><span>Версия сервера</span><strong>{status.version==='unversioned'?'Версия разработки':status.version}</strong></div>
 <div class="row spread"><span>Задержка очереди</span><strong class:warning={status.oldest_ready_seconds>180}>{status.oldest_ready_seconds} сек.</strong></div>
 {#if status.oldest_expired_lease_seconds!==undefined}
  <div class="row spread"><span>Просрочка обработки</span><strong class:warning={status.oldest_expired_lease_seconds>180}>{status.oldest_expired_lease_seconds} сек.</strong></div>
 {/if}
 {#if status.host}
  <h3>Проверки компонентов</h3>
  <small>Данные VPS: {time(status.host.observed_at)}</small>
  {#each Object.entries(names) as [key,name]}
   {@const state=status.host.services[key]||'unknown'}
   <div class="component-status"><span>{name}</span><strong class:warning={state==='unhealthy'||state==='stopped'}>{labels[state]||labels.unknown}</strong></div>
  {/each}
  <small>Проверки контейнеров не гарантируют успешность всех пользовательских действий.</small>
 {:else}
  <p>Нет свежих данных сервера. Состояние компонентов неизвестно.</p>
 {/if}
</div>
{#if status.host}
 <div class="panel stack">
  <h3>Ресурсы сервера</h3>
  {#each [['Оперативная память',status.host.memory],['Диск',status.host.disk]] as [label,resource]}
   <div class="stack"><strong>{label}</strong>{#if resource&&typeof resource!=='string'}<progress max={resource.total} value={resource.total-resource.available} aria-label={String(label)}></progress><small>Доступно {size(resource.available)} из {size(resource.total)}</small>{:else}<small>Нет данных</small>{/if}</div>
  {/each}
 </div>
 <div class="panel stack">
  <h3>Резервные копии</h3>
  {#if status.host.backup_at}
   <div>Последний архив: {time(status.host.backup_at)}</div>
   {#if Date.parse(status.checked_at)-Date.parse(status.host.backup_at)>36*3600000}<p class="warning">Новой копии нет более 36 часов.</p>{/if}
   <small>Наличие архива не подтверждает возможность восстановления.</small>
  {:else}<p>Нет данных о резервных копиях.</p>{/if}
 </div>
{/if}
<style>
 .stack{min-width:0}.row{flex-wrap:wrap;gap:4px 12px}.row strong{overflow-wrap:anywhere}.component-status{display:grid;grid-template-columns:minmax(0,1fr) auto;align-items:start;gap:8px}.component-status strong{text-align:right}.warning{color:#b45309}progress{width:100%;accent-color:var(--accent,currentColor)}h2,h3{margin:0}
</style>
