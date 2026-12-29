<script module lang="ts">
    import type {Draft} from './state';

    export function confirmationTitle(draft: Draft) {
        if (draft.goal_profile?.goal === 'maintain') return 'Перейти к поддержанию веса?';
        if (draft.proposal) return 'Обновить цели питания?';
        if (draft.kind === 'target') return 'Применить цели питания?';
        if (draft.kind === 'delete_entry') return 'Удалить запись?';
        if (draft.kind === 'measure') return 'Заменить запись веса?';
        return 'Подтвердить изменение?';
    }
</script>

<script lang="ts">
    import {metrics} from './copy';
    import {nutritionDisplay, type Nutrition} from './state';
    import TargetComparison from './TargetComparison.svelte';

    export let draft: Draft;
    export let current: Nutrition | null | undefined;
    export let busy: boolean;
    export let confirm: () => void;
    export let cancel: () => void;
    $: previous = draft.previous ?? current;
</script>

{#if draft.kind === 'delete_entry'}
    <p>Запись будет удалена из дневника.</p>
{:else if draft.kind === 'measure'}
    <p>В дневнике уже есть вес за этот день. Новое значение заменит прежнее.</p>
{:else if draft.kind === 'move'}
    <p>{draft.replacement ? 'Запись веса за выбранный день будет заменена.' : 'Запись будет перенесена.'}</p>
{:else if draft.target}
    {#if draft.goal_profile?.goal === 'maintain'}
        <p>Судя по динамике веса, вы достигли цели. После подтверждения Nutrium изменит цель по весу на «Поддерживать вес» и применит указанные цели питания.</p>
    {:else if draft.proposal}
        <p>Nutrium предлагает изменить цели питания с учётом новой оценки расхода энергии.</p>
    {/if}
    {#if previous}
        <TargetComparison current={previous} proposed={draft.target}/>
    {:else}
        {#each metrics as [key, label, unit]}
            <div class="row spread">
                <span>{label}</span>
                <strong>{nutritionDisplay(draft.target[key])} {unit}</strong>
            </div>
        {/each}
    {/if}
{/if}
<button class:primary={draft.kind !== 'delete_entry'} class:danger={draft.kind === 'delete_entry'}
    disabled={busy} on:click={confirm}>
    {draft.kind === 'target' ? 'Применить' : draft.kind === 'delete_entry' ? 'Удалить' : 'Подтвердить'}
</button>
<button disabled={busy} on:click={cancel}>Отмена</button>
