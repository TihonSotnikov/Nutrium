<script lang="ts">
    import {portionNumber} from '../../runtime/portion';
    import { metrics, units } from '../../runtime/copy';
    import {
        canonicalBasis,
        changeFoodUnit,
        number,
        quantityInBasis,
        total,
        type Food,
    } from '../../runtime/state';
    export let food: Food;
    export let changed: (food: Food) => void;
    export let compact = false;
    export let highlightMissing = true;
    export let estimatedFields: string[] = [];
    let amountInput: string | undefined;
    let error = '';
    let rebased = false;
    let conversionSource: Food | null = null;
    let requestDensity = false;
    function change(key: keyof Food, value: unknown) {
        const next = canonicalBasis({ ...food, [key]: value });
        changed(next);
        try {
            total(next);
            error = '';
        } catch (e) {
            error = (e as Error).message;
        }
    }
    function changeUnit(unit: Food['unit']) {
        try {
            const previous = food;
            const result = changeFoodUnit(food, unit);
            changed(result.food);
            rebased = result.rebased;
            conversionSource = result.rebased ? previous : null;
            requestDensity = false;
            try {
                total(result.food);
                error = '';
            } catch (e) {
                error = (e as Error).message;
            }
        } catch (e) {
            error = (e as Error).message;
        }
    }
    function changeNumber(key: keyof Food, value: string) {
        try {
            const parsed = value.trim() ? number(value) : null;
            if ((key === 'density' || key === 'serving_mass') && parsed !== null && parsed <= 0)
                throw new Error('Укажите положительное значение.');
            if (key === 'density' && conversionSource && requestDensity && parsed !== null) {
                changed(
                    canonicalBasis({
                        ...food,
                        basis: conversionSource.basis,
                        basis_unit: conversionSource.basis_unit,
                        basis_amount: conversionSource.basis_amount,
                        density: parsed,
                    }),
                );
                conversionSource = null;
                requestDensity = false;
                rebased = false;
                error = '';
                return;
            }
            if (
                key === 'density' &&
                parsed === null &&
                food.unit !== food.basis_unit &&
                (food.unit === 'ml' || food.basis_unit === 'ml') &&
                food.density
            ) {
                const values = total(food);
                changed(
                    canonicalBasis({
                        ...food,
                        density: null,
                        basis_unit: food.unit,
                        basis_amount: food.amount,
                        basis: values,
                    }),
                );
                rebased = true;
                error = '';
                return;
            }
            change(key, parsed ?? (key === 'amount' ? NaN : null));
        } catch (e) {
            change(key, NaN);
            error = (e as Error).message;
        }
    }
    function factorFor(item: Food) {
        try {
            const f = quantityInBasis(item) / item.basis_amount;
            return Number.isFinite(f) && f > 0 ? f : null;
        } catch {
            return null;
        }
    }
    $: factor = factorFor(food);
    function correction(key: keyof Food['basis'], value: string) {
        conversionSource = null;
        requestDensity = false;
        try {
            const factor = factorFor(food) ?? 1;
            let parsed = NaN;
            try {
                if (value.trim()) parsed = number(value) / factor;
            } catch (e) {
                changed(canonicalBasis({ ...food, basis: { ...food.basis, [key]: NaN } }));
                throw e;
            }
            const next = canonicalBasis({ ...food, basis: { ...food.basis, [key]: parsed } });
            changed(next);
            error = '';
        } catch (e) {
            error = (e as Error).message;
        }
    }
    function actual(item: Food, key: keyof Food['basis']) {
        try {
            const v = factorFor(item) === null ? item.basis[key] : total(item)[key];
            return Number.isFinite(v) ? String(Math.round(v * 10) / 10) : '';
        } catch {
            return '';
        }
    }
    function display(v: number | null | undefined) {
        return v != null && Number.isFinite(v) ? String(Math.round(v * 10) / 10) : '';
    }
</script>

<div class="stack food-fields" class:compact>
    <label class="basis-row"
        ><span>Название</span><input
            class:needs-review={highlightMissing &&
                (!food.name.trim() ||
                    ['нет названия', 'продукт с этикетки', 'продукт по штрихкоду'].includes(
                        food.name.toLowerCase(),
                    ))}
            value={food.name}
            maxlength="120"
            on:input={(e) => change('name', e.currentTarget.value)}
        /></label
    >
    <div class="basis-row">
        <span>Количество</span><span class="row"
            >{#if amountInput === undefined && portionNumber(food.amount).approximate}≈{/if}<input
                class:needs-review={highlightMissing && (!Number.isFinite(food.amount) || food.amount <= 0)}
                aria-label="Количество"
                inputmode="decimal"
                value={amountInput ?? portionNumber(food.amount).text}
                on:input={(e) => {
                    amountInput = e.currentTarget.value;
                    changeNumber('amount', amountInput);
                }}
                on:blur={() => (amountInput = undefined)}
            /><select
                aria-label="Единица"
                value={food.unit}
                on:change={(e) => changeUnit(e.currentTarget.value as Food['unit'])}
                >{#each Object.entries(units) as [key, label]}<option value={key}>{label}</option
                    >{/each}</select
            ></span
        >
    </div>
    {#if food.unit === 'serving' || food.basis_unit === 'serving'}<label class="basis-row"
            ><span>Вес порции, г</span><input
                inputmode="decimal"
                value={display(food.serving_mass)}
                on:change={(e) => changeNumber('serving_mass', e.currentTarget.value)}
            /></label
        >{/if}
    {#if requestDensity || (food.unit !== food.basis_unit && (food.unit === 'ml' || food.basis_unit === 'ml'))}<label
            class="basis-row"
            ><span>Плотность, г/мл (необязательно)</span><input
                inputmode="decimal"
                value={display(food.density)}
                on:change={(e) => changeNumber('density', e.currentTarget.value)}
            /></label
        >{/if}
    {#if rebased}<small class="field-hint"
            >Перевод между единицами неизвестен. Сохранены введённые КБЖУ для указанного количества в новой
            единице. Проверьте их перед сохранением.</small
        >{#if conversionSource && !requestDensity}<button
                type="button"
                class="quiet"
                on:click={() => (requestDensity = true)}>Пересчитать по плотности</button
            >{/if}{/if}
    {#if factor === null}<small
                >Пищевая ценность на {display(food.basis_amount)} {units[food.basis_unit]}</small
            >{/if}{#each metrics as [key, label, unit]}<label class="basis-row"
                ><span>{label}, {unit}</span><input
                    class:needs-review={(highlightMissing && !Number.isFinite(food.basis[key])) ||
                        estimatedFields.includes(key)}
                    aria-label={label + ', ' + unit}
                    inputmode="decimal"
                    value={actual(food, key)}
                    on:change={(e) => correction(key, e.currentTarget.value)}
                /></label
            >{/each}
        <small class="field-hint"
            >Вы можете изменить любое значение вручную. Связанные показатели пересчитаются автоматически</small
        >
    {#if error}<div class="error" role="alert">{error}</div>{/if}
</div>
