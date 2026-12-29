/** Calendar labels and visual groups are independent of device language. */
import {type Entry} from './state';

/** Match the whole kcal/grams shown on the card. Do not round the diary itself. */
export function displayProgress(actual:number, target?:number) {
    if (target == null || !Number.isFinite(actual) || !Number.isFinite(target) || Math.round(target) <= 0) return null;
    const goal = Math.round(target);
    const value = Math.max(0, Math.round(actual));
    const remaining = goal - value;
    const ratio = value / goal;
    const percent = Math.round(ratio * 100);
    // Reserve 100% for a matching total, even a single kcal either side.
    const percentLabel = percent >= 1000 ? '≥1000'
        : percent === 100 && remaining !== 0 ? (remaining > 0 ? '<100' : '>100')
        : percent === 0 && value > 0 ? '<1' : String(percent);
    return {
        fraction: Math.min(1, ratio),
        over: remaining < 0,
        label: remaining === 0 ? 'Цель достигнута' : remaining > 0 ? 'Осталось' : 'Сверх цели',
        difference: Math.abs(remaining),
        percentLabel,
    };
}

export function dateLabel(date:string,today:string) {
    const relative=Math.round((Date.parse(date+'T00:00:00Z')-Date.parse(today+'T00:00:00Z'))/86400000);
    const nearby=['Позавчера','Вчера','Сегодня','Завтра','Послезавтра'];
    if(relative>=-2&&relative<=2)return nearby[relative+2];
    return new Intl.DateTimeFormat('ru-RU',{day:'numeric',month:'long',...(date.slice(0,4)!==today.slice(0,4)?{year:'numeric'}:{}),timeZone:'UTC'}).format(new Date(date+'T00:00:00Z')).replace(/ г\.$/,'');
}

// A confirmation outside its selected logical day is not an observed meal time.
export function mealGroup(entry:Pick<Entry,'local_time'|'within_day'>,boundaryMinute:number) {
    if(!entry.local_time||!entry.within_day)return 'unknown';
    const [h,m]=entry.local_time.split(':').map(Number),minute=h*60+m;
    return minute>=1020||minute<Math.min(boundaryMinute,720)?'evening':minute>=720?'midday':'morning';
}
