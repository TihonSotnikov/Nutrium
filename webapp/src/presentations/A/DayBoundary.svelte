<script lang="ts">
    import { clockText } from '../../runtime/meal-plan';
    export let minute: number;
    export let activeMinute: number;
    export let nextBoundary: string | undefined;
    export let zone: string;
    export let disabled = false;
    export let change: (minute: number) => void;
    let selected = minute;
    $: if (minute !== undefined) selected = minute;
    $: position = (Math.max(0, Math.min(1410, Math.round(selected / 30) * 30)) / 1410) * 100;
    $: effective = nextBoundary
        ? new Date(nextBoundary).toLocaleString('ru-RU', {
              day: 'numeric',
              month: 'long',
              hour: '2-digit',
              minute: '2-digit',
              timeZone: zone,
          })
        : 'после окончания текущего дня';
</script>

<div class="panel settings-clock">
    <div class="day-boundary-slider" style:--position={position + '%'}>
        <output class="day-boundary-bubble" for="day-boundary">{clockText(selected)}</output>
        <input
            id="day-boundary"
            type="range"
            min="0"
            max="1410"
            step="30"
            value={selected}
            aria-label="Начало дня"
            aria-valuetext={clockText(selected)}
            {disabled}
            on:input={(e) => (selected = Number(e.currentTarget.value))}
            on:change={() => {
                if (selected !== minute) change(selected);
            }}
        />
    </div>
    <div class="day-boundary-ticks" aria-hidden="true">
        <span>00:00</span><span>06:00</span><span>12:00</span><span>18:00</span><span>24:00</span>
    </div>
    <p class="settings-note">Записи до {clockText(selected)} относятся к предыдущему дню.</p>
    <p class="settings-note">
        {selected !== activeMinute
            ? 'Сейчас начало дня — ' +
              clockText(activeMinute) +
              '. Новое время вступит в силу ' +
              effective +
              '.'
            : 'Изменения вступят в силу после окончания текущего дня дневника.'}
    </p>
</div>
