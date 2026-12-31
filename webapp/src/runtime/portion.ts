import {units} from './copy';
import {number, total, type Draft, type Food} from './state';

const decimal = new Intl.NumberFormat('ru-RU', {maximumFractionDigits: 2, useGrouping: false});

export function portionNumber(value: number) {
    if (!Number.isFinite(value)) return {text: '', approximate: false};
    const text = decimal.format(value);
    const difference = Math.abs(number(text) - value);
    return {text, approximate: difference > Number.EPSILON * Math.abs(value) * 4};
}

function measure(amount: number, unit: Food['unit'], estimated = false) {
    const {text, approximate} = portionNumber(amount);
    return (estimated || approximate ? '≈ ' : '') + text + ' ' + units[unit];
}

export function pieceMeasure(food: Food | null, estimated = false) {
    if (!food || !Number.isFinite(food.amount)) return '';
    if (food.unit !== 'serving') return measure(food.amount, food.unit, estimated);
    return food.serving_mass ? measure(food.amount * food.serving_mass, 'g', estimated) : '';
}

export function portionText(food: Food) {
    if (!food.item_count) return measure(food.amount, food.unit);
    return [food.item_count + ' шт.', pieceMeasure(food)].filter(Boolean).join(' · ');
}

export function portionInput(food: Food) {
    return String(food.item_count ?? food.amount).replace('.', ',');
}

// Older local drafts use the unsuffixed key for grams, mL or servings.
export function reviewPortion(food: Food, group: Draft | null, index: number, amounts: Record<string, string>) {
    const base = (group?.id || 'local') + ':' + index;
    const pieces = !!food.item_count && amounts[base] === undefined;
    const key = pieces ? base + ':pieces' : base;
    const raw = amounts[key];
    const source = group?.items?.length === 1 ? group.label_source : undefined;
    const shown = raw === undefined ? food : withPortion(food, raw, pieces, source) ?? {...food, amount: NaN};
    return {key, pieces, raw, shown};
}

function amountForCount(food: Food, count: number, source?: Draft['label_source']) {
    const pieces = Number(source?.serving_pieces);
    if (pieces > 0) {
        if (food.unit === 'serving') return count / pieces;
        const size = Number(food.unit === 'g' ? source?.serving_mass : source?.serving_volume);
        if (size > 0) return count * size / pieces;
    }
    return food.amount * count / food.item_count!;
}

export function withPortion(food: Food, raw: string, pieces = !!food.item_count, source?: Draft['label_source']): Food | null {
    try {
        if (!/^(?:\d+(?:[.,]\d*)?|[.,]\d+)$/.test(raw.trim())) return null;
        const value = number(raw);
        if (value <= 0 || (pieces && value > 1000)) return null;
        if (value === (pieces ? food.item_count : food.amount)) return food;
        const amount = pieces ? amountForCount(food, value, source) : value;
        if (!(amount > 0 && amount <= 100000)) return null;
        const adjusted = {...food, amount, item_count: pieces && Number.isInteger(value) ? value : null};
        if (Object.values(total(adjusted)).some(v => !Number.isFinite(v) || v < 0 || v > 1000000)) return null;
        return adjusted;
    } catch { return null; }
}
