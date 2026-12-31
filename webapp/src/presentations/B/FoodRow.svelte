<script lang="ts">
    import {portionText} from '../../runtime/portion';
    import type {Food} from '../../runtime/state';
    import type {RendererRuntime} from '../../runtime/contract';
    import Icon from './Icon.svelte';
    export let runtime:RendererRuntime;
    export let food:Food;
    export let edit:()=>void;
    export let add:()=>void;
    const {boot,busy,retrySourceId}=runtime.state;
    const {foodTotal}=runtime.actions;
</script>

   <div class="saved-meal row">
     <button type="button" class="saved-meal-card grow" disabled={$busy||!!$retrySourceId} on:click={edit}>
       <span class="saved-meal-name"><strong>{food.name}</strong><small>{portionText(food)}</small></span>
       <strong class="saved-meal-calories">{foodTotal(food,'kcal')} <small>ккал</small></strong>
     </button>
     <button type="button" class="primary saved-meal-add" aria-label={'Записать '+food.name} disabled={$busy||!!$retrySourceId} on:click={add}><Icon name="plus" size={18}/></button>
   </div>
