import {expect, type Locator} from '@playwright/test';

export async function setDateWheel(dialog: Locator, name: string, value: number) {
 const wheel=dialog.getByRole('spinbutton',{name,exact:true});
 await expect(wheel).toBeVisible();
 const current=Number(await wheel.getAttribute('aria-valuenow'));
 const difference=value-current;
 const page=difference>0?'PageUp':'PageDown';
 const step=difference>0?'ArrowUp':'ArrowDown';
 for(let i=0;i<Math.floor(Math.abs(difference)/10);i++)await wheel.press(page);
 for(let i=0;i<Math.abs(difference)%10;i++)await wheel.press(step);
 await expect(wheel).toHaveAttribute('aria-valuenow',String(value));
}

export async function setDateWheels(dialog: Locator, date: string) {
 const [year,month,day]=date.split('-').map(Number);
 await setDateWheel(dialog,'Год',year);
 await setDateWheel(dialog,'Месяц',month);
 await setDateWheel(dialog,'День',day);
}
