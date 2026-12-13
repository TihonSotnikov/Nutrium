<script lang="ts">
    import { age, profileRows, type Profile } from '../../runtime/profile-flow';
    import SettingsGroup from './SettingsGroup.svelte';
    import SettingsRow from './SettingsRow.svelte';
    export let profile: Profile;
    export let edit: (step: number) => void;
    export let readonly = false;
    export let initial = false;
    export let settings = false;
    export let includeGoal = true;
    $: rows = profileRows(profile, initial);
</script>

{#if settings}
    {#each [{ title: 'Личные данные', steps: [1, 9, 10] }, { title: 'Активность', steps: [3, 4, 6] }, { title: 'Цель по весу', steps: includeGoal ? [0, 13] : [] }, { title: '', steps: [7] }] as group}
        {@const members = rows.filter((row) => group.steps.includes(row.step))}
        {#if members.length}
            <SettingsGroup title={group.title}>
                {#each members as row}
                    <SettingsRow
                        label={row.label}
                        value={row.value}
                        accessibleLabel={'Изменить: ' + row.label}
                        action={() => edit(row.step)}
                    />
                {/each}
            </SettingsGroup>
        {/if}
    {/each}
{:else}
    <div class="panel stack">
        {#each profileRows(profile, initial).filter((row) => !initial || (age(profile.birth, profile.zone) ?? 14) >= 14 || ![9, 10, 11, 3, 4, 6, 13].includes(row.step)) as row}
            <div class="row spread profile-row">
                <div class="grow">
                    <small>{row.label}</small>
                    <div>{row.value}</div>
                </div>
                {#if !readonly && (!('readonly' in row && row.readonly) || (initial && row.step === 11))}
                    <button
                        class="quiet"
                        aria-label={'Изменить: ' + row.label}
                        on:click={() => edit(row.step)}>Изменить</button
                    >
                {/if}
            </div>
        {/each}
    </div>
{/if}
