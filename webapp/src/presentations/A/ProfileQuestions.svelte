<script lang="ts">
    import { durations, goals, routines, training } from '../../runtime/copy';
    import { deviceZone, localDate, type Profile } from '../../runtime/profile-flow';
    import { round } from '../../runtime/state';
    import { createGoalEstimate } from '../../runtime/goal-estimate';
    import { onDestroy } from 'svelte';
    import SettingsGroup from './SettingsGroup.svelte';
    import GoalDuration from '../../runtime/GoalDuration.svelte';
    const estimator = createGoalEstimate();
    const estimate = estimator.estimate,
        estimateError = estimator.error;
    $: estimator.update(profile, step);
    onDestroy(estimator.destroy);
    export let profile: Profile;
    export let step: number;
    export let editing = false;
    export let focused = false;
    export let circumstances: (answer: string) => void;
    const zones = typeof Intl.supportedValuesOf === 'function' ? Intl.supportedValuesOf('timeZone') : [];
</script>

{#snippet options(field: string, values: readonly (readonly [string, string, string?])[])}
    <SettingsGroup>
        {#each values as [key, label, description]}
            <label class="settings-row settings-choice">
                <span class="settings-label"
                    >{label}{#if description}<small>{description}</small>{/if}</span
                >
                <input
                    type="radio"
                    name={'profile-' + field}
                    checked={profile[field] === key}
                    on:change={() => (profile = { ...profile, [field]: key })}
                />
            </label>
        {/each}
    </SettingsGroup>
{/snippet}
{#snippet numericRow(field: string, label: string, unit: string)}
    <label class="settings-row">
        <span class="settings-label">{label}</span>
        <span class="settings-amount"
            ><input
                aria-label={label + ', ' + unit}
                inputmode="decimal"
                value={profile[field] ?? ''}
                style:width={Math.max(4, Math.min(9, String(profile[field] ?? '').length + 1)) + 'ch'}
                on:focus={(e) => e.currentTarget.select()}
                on:input={(e) => (profile = { ...profile, [field]: e.currentTarget.value })}
            /><small>{unit}</small></span
        >
    </label>
{/snippet}
{#snippet numericField(field: string, label: string, unit: string)}
    <SettingsGroup>{@render numericRow(field, label, unit)}</SettingsGroup>
{/snippet}
{#if step === 0}
    {#if !focused}<h2>Какая у вас цель по весу?</h2>{/if}
    {@render options('goal', goals)}
    {#if profile.goal && profile.goal !== 'maintain'}
        <SettingsGroup>
            {@render numericRow('goal_weight', 'Желаемый вес (необязательно)', 'кг')}
            {#if profile.goal_weight}
                <GoalDuration months={profile.goal_months || 6} change={months => profile = {...profile, goal_months: months}}/>
            {/if}
        </SettingsGroup>
    {/if}
    {#if !focused}<small>От выбранной цели зависит рекомендуемое потребление калорий.</small>{/if}
{:else if step === 1}
    {#if focused}<SettingsGroup
            ><label class="settings-row"
                ><span class="settings-label">Дата</span><input
                    class="birth-date"
                    aria-label="Дата рождения"
                    type="date"
                    bind:value={profile.birth}
                    max={localDate(profile.zone)}
                /></label
            ></SettingsGroup
        >
    {:else}<h2>Укажите дату рождения</h2>
        <input
            class="birth-date"
            aria-label="Дата рождения"
            type="date"
            bind:value={profile.birth}
            max={localDate(profile.zone)}
        />{/if}
{:else if [2, 9, 10, 11].includes(step)}
    {#if !focused || step === 2}<h2>
            {step === 2
                ? 'Пол, рост и вес'
                : step === 9
                  ? 'Укажите пол'
                  : step === 10
                    ? 'Укажите рост'
                    : 'Исходный вес'}
        </h2>{/if}
    {#if step === 2 || step === 9}
        {@render options('sex', [
            ['male', 'Мужской'],
            ['female', 'Женский'],
        ])}
    {/if}
    {#if step === 2 || step === 10}
        {@render numericField('height', focused && step === 10 ? 'Значение' : 'Рост', 'см')}
    {/if}
    {#if step === 2 || step === 11}
        {@render numericField('weight', editing && step === 11 ? 'Исходный вес' : 'Текущий вес', 'кг')}
        {#if editing}<small
                >Это исходное значение для расчёта. Обычные измерения записываются в дневнике.</small
            >{/if}
    {/if}
{:else if step === 3}
    {#if !focused}<h2>Какими тренировками вы занимаетесь?</h2>{/if}{@render options('training', training)}
    <small
        >Силовые упражнения подразумевают нагрузку на мышцы с отягощениями или собственным весом и направлены
        преимущественно на развитие силы, а не выносливости</small
    >
{:else if step === 4}
    {#if focused}<p class="settings-note">Сколько времени в неделю занимают ваши тренировки?</p>{:else}<h2>
            Сколько времени в неделю занимают ваши тренировки?
        </h2>{/if}{@render options('training_duration', durations)}
{:else if step === 6}
    {#if focused}<p class="settings-note">Как обычно проходит ваш день, не считая тренировок?</p>{:else}<h2>
            Как обычно проходит ваш день, не считая тренировок?
        </h2>{/if}{@render options('everyday_routine', routines)}
{:else if step === 7}
    {#if !focused}<h2>Есть ли обстоятельства, которые важно учесть?</h2>{/if}
    <p>
        Например, беременность, кормление грудью, расстройство пищевого поведения или заболевание, требующее
        особого питания.
    </p>
    {#if focused}{@render options('circumstance_answer', [
            ['yes', 'Есть'],
            ['no', 'Нет'],
            ['skip', 'Пропустить'],
        ])}<button
            class="primary"
            disabled={!profile.circumstance_answer}
            on:click={() => circumstances(profile.circumstance_answer)}>Готово</button
        >{:else}{#each [['yes', 'Есть'], ['no', 'Нет'], ['skip', 'Пропустить']] as [key, label]}
            <button on:click={() => circumstances(key)}>{label}</button>
        {/each}{/if}
{:else if step === 12}
    <h2>Укажите часовой пояс</h2>
    <p>Не удалось определить действительный часовой пояс автоматически.</p>
    <label
        >Город или часовой пояс<input
            list="setup-zones"
            bind:value={profile.zone}
            placeholder="Europe/Moscow"
        /></label
    >
    <datalist id="setup-zones"
        >{#each zones as zone}<option value={zone}></option>{/each}</datalist
    >
    <button on:click={() => (profile = { ...profile, zone: deviceZone() })}
        >Использовать часовой пояс устройства</button
    >
{:else if step === 13}
    {#if !focused}<h2>Темп изменения веса</h2>{/if}
    <p>
        Оставьте поле пустым для автоматического расчёта. Nutrium ограничивает расчёт консервативными
        границами применимости и не обещает конкретную скорость изменения веса.
    </p>
    {#if focused}{@render numericField('pace', 'Желаемый темп', 'кг/нед.')}{:else}<label
            >Желаемый темп, кг в неделю<input inputmode="decimal" bind:value={profile.pace} /></label
        >{/if}
{/if}

{#if $estimate}<div class="panel stack">
        <small>Ориентировочная дата достижения</small><strong
            >{new Intl.DateTimeFormat('ru-RU', {
                day: 'numeric',
                month: 'long',
                year: 'numeric',
                timeZone: 'UTC',
            }).format(new Date($estimate.date + 'T12:00:00Z'))}</strong
        ><span>≈ {round(Math.abs($estimate.pace))} кг в неделю</span><small
            >Это ориентир. Расчёт дневной цели учитывает допустимые ограничения.</small
        >
    </div>{/if}
{#if $estimateError}<small class="error">{$estimateError}</small>{/if}
