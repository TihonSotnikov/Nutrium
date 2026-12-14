<script lang="ts">
    import AppearanceChoices from '../../runtime/AppearanceChoices.svelte';
    import VersionFooter from '../../runtime/VersionFooter.svelte';
    import AdminPanel from "../../runtime/AdminPanel.svelte";
 import AdminFeedbackDetails from '../../runtime/AdminFeedbackDetails.svelte';
    import type { RendererRuntime } from '../../runtime/contract';
    import { fullDate, type Bootstrap } from '../../runtime/state';
    import { goals } from '../../runtime/copy';
    import MealPlanSettings from './MealPlanSettings.svelte';
    import SettingsGroup from './SettingsGroup.svelte';
    import SettingsRow from './SettingsRow.svelte';
    import SettingsSwitch from './SettingsSwitch.svelte';
    import DayBoundary from './DayBoundary.svelte';
    export let runtime: RendererRuntime;
    export let bootstrap: Bootstrap;

    const {
        adminRows,
        boundary,
        boundaryRevision,
        mealPlan,
        mealSettings,
        mealSettingsDirty,
        mealSettingsTitle,
        reportPeriod,
        reportTime,
        reportWeekday,
        settingsPage,
        weightDays,
        weightEnabled,
        weightGap,
        weightTime,
        zone,
        busy,
        currentDay,
    } = runtime.state;
    const {
        askSettingsConfirm,
        changeBoundary,
        changeNotification,
        changeNotificationTime,
        changeWeightDay,
        changeWeightGap,
        changeWeightRecording,
        loadSettings,
        navigate,
        openAccess,
        openAdmin,
        openMeals,
        openProfile,
        openReport,
        openSettingsPage,
        openTarget,
        perform,
        saveMealLayout,
        saveMealSettings,
    } = runtime.actions;
</script>

{#if !$settingsPage}
    <div class="settings-root">
        <SettingsGroup title="Персонализация">
            <SettingsRow label="Профиль" icon="user" action={openProfile} />
            {#if bootstrap.personal_available}<SettingsRow
                    label="Цели питания"
                    icon="target"
                    detail={goals.find(([key]) => key === bootstrap?.profile?.goal)?.[1] || ''}
                    disabled={$busy}
                    action={() => perform(openTarget)}
                />{/if}
        </SettingsGroup>
        <SettingsGroup title="Дневник">
            <SettingsRow
                label="Приёмы пищи"
                icon="meal"
                detail={$mealPlan?.enabled ? 'По приёмам пищи' : 'Одним списком'}
                action={() => openSettingsPage('meals')}
            />
            <SettingsRow
                label="Сохранённые блюда"
                icon="saved"
                disabled={$busy}
                action={() => perform(openMeals)}
            />
            <SettingsRow
                label="Начало дня"
                icon="clock"
                value={$boundary}
                action={() => openSettingsPage('clock')}
            />
        </SettingsGroup>
        <div id="weight-recording-settings">
            <SettingsGroup title="Вес и уведомления">
                {#if bootstrap.neutral_diary}<SettingsRow
                        label="Запись веса"
                        icon="weight"
                        value="Недоступна"
                    />{:else}<SettingsSwitch
                        label="Запись веса"
                        icon="weight"
                        checked={bootstrap.weight_recording}
                        disabled={$busy}
                        change={changeWeightRecording}
                    />{/if}
                <SettingsRow
                    label="Уведомления"
                    icon="bell"
                    detail={bootstrap.neutral_diary ? 'Недоступны' : !bootstrap.weight_recording
                        ? 'Приостановлены'
                        : $weightEnabled && bootstrap.can_weigh
                          ? 'Взвешивание в ' + $weightTime
                          : ''}
                    action={() => {
                        loadSettings();
                        openSettingsPage('notifications');
                    }}
                />
            </SettingsGroup>
        </div>
        {#if bootstrap.personal_available}<SettingsGroup title="Статистика"
                ><SettingsRow
                    label="Отчёты"
                    icon="report"
                    disabled={$busy}
                    action={() => perform(() => openReport())}
                /></SettingsGroup
            >{/if}
        <SettingsGroup title="Оформление"><AppearanceChoices {runtime}/></SettingsGroup>
        <SettingsGroup title="Приложение">
            <SettingsRow
                label="Лимиты"
                icon="limits"
                value={bootstrap.quota.remaining + ' из ' + bootstrap.quota.limit}
                disabled={$busy}
                action={openAccess}
            />
            <SettingsRow
                label="Данные и конфиденциальность"
                icon="privacy"
                action={() => navigate('privacy')}
            />
            <SettingsRow label="Подробнее о Nutrium" icon="about" action={() => navigate('about')} />
        </SettingsGroup>
        {#if bootstrap.admin}<SettingsGroup title="Тестирование"
                ><SettingsRow
                    label="Админ-панель"
                    disabled={$busy}
                    action={() => perform(openAdmin)}
                /></SettingsGroup
            >{/if}
        <VersionFooter/>
    </div>
{:else if $settingsPage === 'notifications'}
    {#if bootstrap.can_weigh}
        <SettingsGroup title="Взвешивание">
            <SettingsSwitch
                label="Напоминание о взвешивании"
                checked={$weightEnabled}
                disabled={$busy}
                change={(enabled) => changeNotification('weight', { enabled })}
            />
            {#if $weightEnabled}
                <label class="settings-row"
                    ><span class="settings-label">Время</span><input
                        aria-label="Время"
                        class="time-control"
                        type="time"
                        disabled={$busy}
                        value={$weightTime}
                        on:change={(e) => {
                            if (!changeNotificationTime('weight', e.currentTarget.value))
                                e.currentTarget.value = $weightTime;
                        }}
                    /></label
                >
                <div class="settings-days">
                    <span class="settings-label">Дни недели</span>
                    <div class="settings-weekdays" role="group" aria-label="Дни напоминаний">
                        {#each ['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс'] as day, i}<button
                                type="button"
                                class:selected={$weightDays.includes(i)}
                                aria-pressed={$weightDays.includes(i)}
                                disabled={$busy || ($weightDays.includes(i) && $weightDays.length === 1)}
                                on:click={() => changeWeightDay(i)}>{day}</button
                            >{/each}
                    </div>
                </div>
            {/if}
            {#if bootstrap.personal_available}<SettingsSwitch
                    label="Напоминание после трёх дней без записи веса"
                    checked={$weightGap}
                    disabled={$busy}
                    change={changeWeightGap}
                />{/if}
        </SettingsGroup>
    {/if}
    {#if bootstrap.personal_available && bootstrap.weight_recording}
        <SettingsGroup title="Отчёты">
            <label class="settings-row"
                ><span class="settings-label">Периодичность</span><select
                    aria-label="Периодичность отчётов"
                    disabled={$busy}
                    value={$reportPeriod}
                    on:change={(e) => {
                        const period = Number(e.currentTarget.value);
                        e.currentTarget.value = String($reportPeriod);
                        changeNotification('report', { period });
                    }}
                    ><option value={0}>Не отправлять</option><option value={7}>Раз в неделю</option><option
                        value={14}>Раз в две недели</option
                    ></select
                ></label
            >
            {#if $reportPeriod}
                <label class="settings-row"
                    ><span class="settings-label">День недели</span><select
                        disabled={$busy}
                        aria-label="День отчёта"
                        value={$reportWeekday}
                        on:change={(e) => {
                            const weekday = Number(e.currentTarget.value);
                            e.currentTarget.value = String($reportWeekday);
                            changeNotification('report', { weekday });
                        }}
                        >{#each ['Понедельник', 'Вторник', 'Среда', 'Четверг', 'Пятница', 'Суббота', 'Воскресенье'] as d, i}<option
                                value={i}>{d}</option
                            >{/each}</select
                    ></label
                >
                <label class="settings-row"
                    ><span class="settings-label">Время</span><input
                        class="time-control"
                        disabled={$busy}
                        type="time"
                        aria-label="Время отчёта"
                        value={$reportTime}
                        on:change={(e) => {
                            if (!changeNotificationTime('report', e.currentTarget.value))
                                e.currentTarget.value = $reportTime;
                        }}
                    /></label
                >
            {/if}
        </SettingsGroup>
    {/if}
    {#if !bootstrap.neutral_diary && !bootstrap.weight_recording}<div class="panel stack">
            <h2>Запись веса отключена</h2>
            <p class="settings-note">Напоминания о взвешивании и отправка отчётов приостановлены.</p>
            <button disabled={$busy || bootstrap.neutral_diary} on:click={() => changeWeightRecording(true)}
                >Включить запись веса</button
            >
        </div>
    {:else if !bootstrap.can_weigh && !bootstrap.personal_available}<p class="muted">
            Уведомления недоступны с вашими настройками.
        </p>{/if}
{:else if $settingsPage === 'clock'}
    {#key $boundaryRevision}<DayBoundary
            minute={bootstrap.profile?.boundary_minute ?? 240}
            activeMinute={bootstrap.clock?.minute ?? 240}
            nextBoundary={bootstrap.clock?.next_boundary}
            zone={bootstrap.clock?.zone || $zone}
            disabled={$busy}
            change={changeBoundary}
        />{/key}
{:else if $settingsPage === 'meals'}
    {#if $mealPlan}<MealPlanSettings
            bind:this={$mealSettings}
            bind:pageTitle={$mealSettingsTitle}
            bind:dirty={$mealSettingsDirty}
            initial={$mealPlan}
            defaults={bootstrap.meal_plan_defaults || $mealPlan}
            boundary={$currentDay?.boundary_minute ?? 240}
            busy={$busy}
            target={bootstrap.diary?.target?.kcal ?? null}
            showDistribution={bootstrap.personal_available}
            confirm={askSettingsConfirm}
            saveLayout={saveMealLayout}
            save={saveMealSettings}
        />{/if}
{:else if $settingsPage === 'access'}
    <div class="panel stack">
        <p>
            {bootstrap.pilot
                ? 'Бесплатный доступ на время тестирования.'
                : bootstrap.access === 'expired'
                  ? 'Доступ истёк.'
                  : 'Доступ активен.'}
        </p>
        <div class="row spread">
            <strong>Доступно распознаваний</strong><small>За {bootstrap.quota.hours} часов</small>
        </div>
        <div class="row quota-row">
            <div class="big metric">
                {bootstrap.quota.remaining}<small>/{bootstrap.quota.limit}</small>
            </div>
            <div class="progress grow">
                <span
                    style:width={(bootstrap.quota.limit
                        ? Math.min(100, (bootstrap.quota.remaining / bootstrap.quota.limit) * 100)
                        : 0) + '%'}
                ></span>
            </div>
        </div>
        <small
            >Одно распознавание включает последующие уточнения той же записи. Запись сохранённых и последних
            блюд, ручной ввод и редактирование не расходуют лимит.</small
        >{#if bootstrap.quota.next && bootstrap.quota.remaining < bootstrap.quota.limit}<small
                >Следующее распознавание станет доступно: {new Date(bootstrap.quota.next).toLocaleString(
                    'ru-RU',
                    {
                        day: '2-digit',
                        month: '2-digit',
                        year: 'numeric',
                        hour: '2-digit',
                        minute: '2-digit',
                        timeZone: bootstrap.clock?.zone,
                    },
                )}</small
            >{/if}
    </div>
{:else if $settingsPage === 'admin'}
    <AdminPanel/>

{/if}
