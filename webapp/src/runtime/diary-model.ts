/** Calendar labels and visual groups are independent of device language. */
import {type Entry} from './state';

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
