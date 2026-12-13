import {telegram} from '../runtime/state';
export interface NativeChrome { header:string; background:string; bottomBar:string }
export const neutralChrome:NativeChrome={header:'#f5f6f3',background:'#f5f6f3',bottomBar:'#ffffff'};
export const startupChrome:NativeChrome={header:'#f4f4f4',background:'#f4f4f4',bottomBar:'#f4f4f4'};
export function syncNativeChrome(colors:NativeChrome){
    try{
        if(telegram?.isVersionAtLeast?.('6.9'))telegram.setHeaderColor?.(colors.header);
        if(telegram?.isVersionAtLeast?.('6.1'))telegram.setBackgroundColor?.(colors.background);
        if(telegram?.isVersionAtLeast?.('7.10'))telegram.setBottomBarColor?.(colors.bottomBar);
        telegram?.SettingsButton?.hide();telegram?.MainButton?.hide();telegram?.SecondaryButton?.hide();
    }catch{/* Native styling is optional on older clients. */}
}
