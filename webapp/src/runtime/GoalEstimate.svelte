<script lang="ts">
    import type {GoalEstimate} from './goal-estimate';
    import {round} from './state';

    export let estimate: GoalEstimate;
    const date = new Intl.DateTimeFormat('ru-RU', {
        day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC',
    });
    $: pace = Math.abs(estimate.pace);
</script>

<div class="panel stack">
    <small>Дата по выбранному сроку</small>
    <strong>{date.format(new Date(estimate.date + 'T12:00:00Z'))}</strong>
    <span>Расчётный темп — {pace < .1 ? 'менее 0,1' : 'около ' + round(pace)} кг в неделю</span>
    <small>Это ориентир. При автоматическом расчёте Nutrium ограничивает дефицит и избыток калорий, поэтому фактический срок может отличаться.</small>
</div>
