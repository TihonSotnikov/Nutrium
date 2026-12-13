/** A short in-memory ring of allowlisted technical events. No request or input data. */
import type {Screen,Telegram} from './state';
import type {RendererId} from './appearance';

export type TechnicalKind='open'|'back'|'network'|'api_client'|'api_server'|'auth'|'recognition'|'media'|'swipe_day'|'swipe_back'|'appearance';
type TechnicalEvent={kind:TechnicalKind;screen:Screen;age_seconds:number};
const history:{kind:TechnicalKind;screen:Screen;time:number}[]=[];
const MAX_EVENTS=20, MAX_AGE=15*60;
export function technicalEvent(kind:TechnicalKind,screen:Screen){
    history.push({kind,screen,time:performance.now()});
    if(history.length>MAX_EVENTS)history.shift();
}
export function clearTechnicalEvents(){history.length=0;}
function recentEvents():TechnicalEvent[]{
    const now=performance.now();
    return history.map(({kind,screen,time})=>({kind,screen,age_seconds:Math.max(0,Math.round((now-time)/1000))})).filter(event=>event.age_seconds<=MAX_AGE);
}
const platforms=['ios','android','android_x','macos','tdesktop','web','weba','webk','unigram','unknown'] as const;
type Platform=typeof platforms[number];
const round=(value:number|undefined)=>typeof value==='number'&&Number.isFinite(value)?Math.max(0,Math.round(value)):undefined;
const version=(value:unknown)=>typeof value==='string'&&/^\d{1,3}(\.\d{1,3}){0,3}$/.test(value)?value:undefined;
// Telegram documents this suffix for Android Mini Apps. Parse only those
// fields, never keep the raw user-agent or query high-entropy client hints.
// https://core.telegram.org/bots/webapps#additional-data-in-user-agent
export function telegramDeviceDetails(platform:string|undefined,userAgent:string){
    const os=platform==='ios'?'iOS':platform==='android'||platform==='android_x'?'Android':platform==='macos'?'macOS':undefined;
    if(os!=='Android')return {os};
    const match=/Telegram-Android\/(\d{1,3}(?:\.\d{1,3}){0,3}) \(([A-Za-z0-9][A-Za-z0-9 ._+()-]{0,63}); Android (\d{1,3}(?:\.\d{1,3}){0,3}); SDK (\d{1,3}); (LOW|AVERAGE|HIGH)\)(?:$|\s)/.exec(userAgent);
    if(!match)return {os};
    return {os,client_version:match[1],device_model:match[2],os_version:match[3],sdk_version:Number(match[4]),performance_class:match[5]};
}
function insets(value:Telegram['safeAreaInset']){
    if(!value)return undefined;
    return {top:round(value.top),bottom:round(value.bottom),left:round(value.left),right:round(value.right)};
}
export type FeedbackContext={
    design:RendererId;screen:Screen;overlay:string;settings_page:string;
    grouped_meals?:boolean;telegram?:Telegram;keyboard_inset:number;
};
export function captureDiagnostics(context:FeedbackContext){
    const t=context.telegram,viewport=window.visualViewport;
    const platform=platforms.includes(t?.platform as Platform)?t!.platform:undefined;
    return {
        schema:1,
        release:import.meta.env.VITE_NUTRIUM_RELEASE||'local',
        design:context.design,
        screen:context.screen,
        overlay:context.overlay,
        settings_page:context.settings_page,
        telegram:{
            platform,api_version:version(t?.version),
            ...telegramDeviceDetails(platform,navigator.userAgent),
            fullscreen:typeof t?.isFullscreen==='boolean'?t.isFullscreen:undefined,
            safe_area:insets(t?.safeAreaInset),
            content_safe_area:insets(t?.contentSafeAreaInset),
        },
        geometry:{
            screen_width:round(window.screen.width),screen_height:round(window.screen.height),
            layout_width:round(window.innerWidth),layout_height:round(window.innerHeight),
            viewport_width:round(viewport?.width),viewport_height:round(viewport?.height),
            viewport_top:round(viewport?.offsetTop),keyboard_inset:round(context.keyboard_inset),
            pixel_ratio:Math.round(window.devicePixelRatio*100)/100,
        },
        preferences:{reduced_motion:matchMedia('(prefers-reduced-motion: reduce)').matches,grouped_meals:context.grouped_meals},
        events:recentEvents(),
    };
}
export type FeedbackDiagnostics=ReturnType<typeof captureDiagnostics>;
