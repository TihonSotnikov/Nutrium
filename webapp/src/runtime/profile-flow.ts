/** Shared questionnaire semantics and profile display model, independent of style. */
import {durations, goals, routines} from './copy';
import {number, round, fullDate} from './state';

export type Profile = Record<string, any>;
export const deviceZone = () => Intl.DateTimeFormat().resolvedOptions().timeZone || '';
export function validZone(zone: string) {
    try { new Intl.DateTimeFormat('ru-RU', {timeZone: zone}); return !!zone; }
    catch { return false; }
}
export function localDate(zone: string) {
    if (!validZone(zone)) return '';
    return new Intl.DateTimeFormat('sv-SE', {
        timeZone: zone, year: 'numeric', month: '2-digit', day: '2-digit'
    }).format(new Date());
}
export function age(birth: string, zone: string): number | null {
    const today = localDate(zone);
    if (!birth || !today) return null;
    return Number(today.slice(0, 4)) - Number(birth.slice(0, 4))
        - (today.slice(5) < birth.slice(5) ? 1 : 0);
}
export function questionnaireSteps(profile: Profile, preferences=false) {
    const ending=preferences?(profileRestricted(profile)?[7,14,8]:[7,14,15,8]):[7,8];
    const years = age(profile.birth, profile.zone);
    if (years !== null && years < 14) return [0, 1, ...ending];
    return profile.training === 'none' ? [0, 1, 2, 3, 6, ...ending] : [0, 1, 2, 3, 4, 6, ...ending];
}
export function profileRestricted(profile: Profile) {
    const years = age(profile.birth, profile.zone) ?? profile.age_years;
    return !!profile.risk || profile.circumstance_answer === 'yes' ||
        profile.personalization === false || (years != null && years < 14);
}
// Questionnaires saved before the goal fields were merged can still contain step 16.
export const resumeQuestionnaireStep = (step:number) => step===16 ? 0 : step;
export function validateStep(raw: Profile, step: number, initial=false): Profile {
    const profile = {...raw};
    if (step === 0) {
        if (!goals.some(([value]) => value === profile.goal)) throw new Error('Выберите цель.');
        if (profile.goal === 'maintain') { profile.goal_weight = null; profile.pace = null; profile.goal_months = null; }
        else {
            profile.goal_weight = String(profile.goal_weight ?? '').trim() ? number(profile.goal_weight) : null;
            if (profile.goal_weight !== null && (profile.goal_weight <= 0 || profile.goal_weight > 1000))
                throw new Error('Проверьте желаемый вес в килограммах.');
            profile.goal_months = profile.goal_weight ? (profile.goal_months || 6) : null;
            if (profile.goal_months) profile.pace = null;
            if (profile.pace && Math.sign(profile.pace) !== (profile.goal === 'lose' ? -1 : 1)) profile.pace = null;
        }
    }
    if (step === 1) {
        const years = age(profile.birth, profile.zone);
        if (!profile.birth || years === null || years < 0 || years > 120 || profile.birth > localDate(profile.zone))
            throw new Error('Проверьте дату рождения.');
        profile.age_years = null;
        profile.age_as_of = null;
    }
    if (step === 2 || step === 9) {
        if (!profile.sex) throw new Error('Укажите пол.');
    }
    if (step === 2 || step === 10) {
        profile.height = number(profile.height ?? '');
        if (profile.height < 35 || profile.height > 275) throw new Error('Проверьте рост в сантиметрах.');
    }
    if (step === 2 || step === 11) {
        profile.weight = number(profile.weight ?? '');
        if (profile.weight < 2 || profile.weight > 700) throw new Error('Проверьте вес в килограммах.');
    }
    if (initial && step === 2 && profile.goal_weight && profile.goal !== 'maintain'
        && (profile.goal === 'lose' ? profile.goal_weight >= profile.weight : profile.goal_weight <= profile.weight))
        throw new Error('Желаемый вес не соответствует выбранной цели. Вернитесь к выбору цели или проверьте текущий вес.');
    if (step === 3) {
        if (!profile.training) throw new Error('Выберите вариант.');
        if (profile.training === 'none') profile.training_duration = 'none';
        else if (profile.training_duration === 'none') profile.training_duration = null;
    }
    if (step === 4 && (!profile.training_duration || profile.training_duration === 'none'))
        throw new Error('Выберите длительность.');
    if (step === 6 && !profile.everyday_routine) throw new Error('Выберите вариант.');
    if (step === 12 && !validZone(profile.zone)) throw new Error('Укажите действительный часовой пояс.');
    if (step === 13) {
        if (profile.pace === '' || profile.pace == null) profile.pace = null;
        else {
            const value = Math.abs(number(profile.pace));
            if (value <= 0 || value > 10) throw new Error('Проверьте темп в кг за неделю.');
            profile.pace = profile.goal === 'lose' ? -value : value;
        }
    }
    return profile;
}
export function withCircumstances(profile: Profile, answer: string, editing: boolean): Profile {
    if (answer === 'skip' && editing) return {...profile, circumstance_answer: answer,
        risk: profile.risk || (profile.circumstance_answer === 'yes' ? 'other' : null)};
    return {...profile, circumstance_answer: answer, personalization: true,
        risk: answer === 'yes' ? profile.risk || 'other' : null};
}
export function profileRows(profile: Profile, initial=false) {
    const training = profile.training === 'none' ? 'Не тренируюсь'
        : profile.training === 'non_resistance' ? 'Без силовой составляющей'
        : profile.training === 'resistance' ? 'С силовой составляющей' : 'Не указано';
    const duration = durations.find(([value]) => value === profile.training_duration)?.[1];
    const routine = routines.find(([value]) => value === profile.everyday_routine)?.[1];
    const goal = goals.find(([value]) => value === profile.goal)?.[1] || 'Не указано';
    return [
        {step: 0, label: 'Цель по весу', value: goal + (profile.goal_weight ? ' · ' + round(profile.goal_weight) + ' кг' : '') + (profile.goal_months && profile.goal_weight ? ' · ' + profile.goal_months + ' мес.' : '')},
        {step: 1, label: 'Дата рождения', value: profile.birth ? fullDate(profile.birth) : (profile.age_years != null ? 'Указан возраст: ' + profile.age_years : 'Не указана')},
        {step: 9, label: 'Пол', value: profile.sex === 'male' ? 'Мужской' : profile.sex === 'female' ? 'Женский' : 'Не указан'},
        {step: 10, label: 'Рост', value: profile.height ? round(profile.height) + ' см' : 'Не указан'},
        ...(initial ? [{step: 11, label: 'Исходный вес', value: profile.weight ? round(profile.weight) + ' кг' : 'Не указан', readonly: !!profile.weight}] : []),
        {step: 3, label: 'Тренировки', value: training},
        ...(profile.training && profile.training !== 'none' ? [{step: 4, label: 'Длительность тренировок', value: duration ? duration + ' в неделю' : 'Не указана'}] : []),
        {step: 6, label: 'Повседневная активность', value: routine || 'Не указана'},
        ...(profile.goal !== 'maintain' && !profile.goal_months ? [{step: 13, label: 'Темп изменения веса', value: profile.pace ? round(Math.abs(profile.pace)) + ' кг/нед.' : 'Авто'}] : []),
        {step: 7, label: 'Особые обстоятельства', value: profile.risk || profile.circumstance_answer === 'yes' ? 'Есть' : profile.circumstance_answer === 'no' ? 'Нет' : 'Не указаны'},
    ];
}
