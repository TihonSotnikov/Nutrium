<script lang="ts">
    export let months: number;
    export let change: (months: number) => void;
</script>

<label class="settings-row goal-duration">
    <span class="row spread">
        <span class="settings-label">Желаемый срок</span>
        <strong class="metric">{months} мес.</strong>
    </span>
    <input aria-label="Срок, месяцев" type="range" min="1" max="24" step="1"
        value={months} on:input={e=>change(Number(e.currentTarget.value))}/>
    <small>Это ориентир, а не гарантированный срок достижения веса.</small>
</label>

<style>
    .goal-duration {
        display: flex;
        flex-direction: column;
        align-items: stretch;
        gap: 4px;
    }
    strong { white-space: nowrap; font-size: 1.15rem; line-height: 1.2; }
    input {
        display: block;
        width: 100%;
        margin: 0;
        padding: 0;
        min-height: 44px;
        border: 0;
        background: transparent;
        accent-color: var(--focus, var(--ink));
    }
</style>
