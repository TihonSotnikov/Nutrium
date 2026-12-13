<script lang="ts">
    export let grouped = false;
    export let disabled = false;
    export let choose: ((value: boolean) => void) | undefined = undefined;
    export let settings = false;
    function select(value: boolean) {
        if (choose) choose(value);
        else grouped = value;
    }
</script>

{#if !settings}<p>
        Выберите, как показывать записи в дневнике. Названия и время приёмов пищи можно изменить в настройках.
    </p>{/if}
<div class="meal-layout-options" role="radiogroup" aria-label="Вид дневника">
    <label class="meal-layout-option" class:chosen={grouped}>
        <div class="meal-example" aria-hidden="true">
            <strong>Обед</strong><span>Суп</span>
            <strong>Перекус</strong><span>Йогурт</span>
            <strong>Завтрак</strong><span>Овсянка</span><span>Кофе</span>
        </div>
        <span class="row spread"
            >По приёмам пищи<input
                type="radio"
                name="meal-layout"
                checked={grouped}
                {disabled}
                on:change={() => select(true)}
            /></span
        >
    </label>
    <label class="meal-layout-option" class:chosen={!grouped}>
        <div class="meal-example" aria-hidden="true">
            <span>Суп</span><span>Йогурт</span><span>Овсянка</span><span>Кофе</span>
        </div>
        <span class="row spread"
            >Одним списком<input
                type="radio"
                name="meal-layout"
                checked={!grouped}
                {disabled}
                on:change={() => select(false)}
            /></span
        >
    </label>
</div>
