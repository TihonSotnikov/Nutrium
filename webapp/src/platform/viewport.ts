/** Shared visual viewport tracking and keyboard focus visibility. */
import {telegram} from '../runtime/state';

const textField='input:not([type=hidden],[type=range],[type=radio],[type=checkbox],[type=button],[type=submit],[type=file],[type=date],[type=time],[type=color],[readonly]),textarea:not([readonly]),[contenteditable=true]';
function focusedField(){
    const active=document.activeElement;
    return active instanceof HTMLElement&&active.matches(textField)?active:null;
}

function pixels(value:string){return Number.parseFloat(value)||0;}

export function keepFocusedVisible(){
    const active=focusedField(),root=document.documentElement;
    if(!active||!root.hasAttribute('data-nutrium-keyboard'))return;
    const viewport=window.visualViewport;
    if(viewport&&Math.abs(viewport.scale-1)>.02)return;
    const style=getComputedStyle(root);
    const top=(viewport?.offsetTop||0)+pixels(style.scrollPaddingTop);
    const bottom=(viewport?.offsetTop||0)+(viewport?.height||window.innerHeight)-12;
    const surface=active.closest<HTMLElement>('.sheet,.capture-panel');
    // Scroll a modal internally. Never scroll the diary behind it.
    const scroller=surface||document.scrollingElement;
    if(!scroller)return;
    const area=surface?.getBoundingClientRect();
    const upper=area?Math.max(top,area.top+12):top;
    const lower=area?Math.min(bottom,area.bottom-12):bottom;
    if(lower<=upper)return;
    const bounds=active.getBoundingClientRect();
    let delta=0;
    if(bounds.height>lower-upper||bounds.top<upper)delta=bounds.top-upper;
    else if(bounds.bottom>lower)delta=bounds.bottom-lower;
    if(Math.abs(delta)>1)scroller.scrollTop+=delta;
}

export function observeViewport(update:(state:{visibleBottom:number;keyboardInset:number})=>void){
    const viewport=window.visualViewport,root=document.documentElement;
    let frame=0,keyboard=false,baseline=0,lastWidth=0;
    let lastTop=-1,lastHeight=-1,lastInset=-1;
    function reveal(){
        cancelAnimationFrame(frame);
        frame=requestAnimationFrame(keepFocusedVisible);
    }
    function sync(){
        // Pinch zoom is not a keyboard resize. Keep the last unzoomed layout
        // and allow the browser to handle magnification and panning.
        if(viewport&&Math.abs(viewport.scale-1)>.02)return;
        const top=Math.max(0,viewport?.offsetTop||0);
        const height=viewport?.height||window.innerHeight;
        const layoutHeight=window.innerHeight;
        if(Math.abs(window.innerWidth-lastWidth)>40){baseline=0;keyboard=false;}
        lastWidth=window.innerWidth;
        const active=focusedField();
        if(!active&&!keyboard)baseline=Math.max(layoutHeight,height);
        else baseline=Math.max(baseline,layoutHeight,height);
        // Some WebViews shrink both viewports; others only shrink the visual
        // viewport. Keep keyboard state until the viewport recovers on blur.
        keyboard=!!(active||keyboard)&&baseline-height>80;
        if(!keyboard&&!active)baseline=Math.max(layoutHeight,height);
        const keyboardInset=Math.max(0,layoutHeight-height-top);
        root.toggleAttribute('data-nutrium-keyboard',keyboard);
        root.style.setProperty('--visible-top',top+'px');
        root.style.setProperty('--visible-height',height+'px');
        root.style.setProperty('--keyboard-inset',keyboardInset+'px');
        update({visibleBottom:top+height,keyboardInset});
        if(top!==lastTop||height!==lastHeight||keyboardInset!==lastInset)reveal();
        lastTop=top;lastHeight=height;lastInset=keyboardInset;
    }
    function focus(){sync();reveal();}
    sync();
    window.addEventListener('resize',sync);
    viewport?.addEventListener('resize',sync);
    viewport?.addEventListener('scroll',sync);
    document.addEventListener('focusin',focus);
    document.addEventListener('focusout',sync);
    telegram?.onEvent?.('viewportChanged',sync);
    telegram?.onEvent?.('safeAreaChanged',focus);
    telegram?.onEvent?.('contentSafeAreaChanged',focus);
    return ()=>{
        cancelAnimationFrame(frame);
        window.removeEventListener('resize',sync);
        viewport?.removeEventListener('resize',sync);
        viewport?.removeEventListener('scroll',sync);
        document.removeEventListener('focusin',focus);
        document.removeEventListener('focusout',sync);
        telegram?.offEvent?.('viewportChanged',sync);
        telegram?.offEvent?.('safeAreaChanged',focus);
        telegram?.offEvent?.('contentSafeAreaChanged',focus);
        root.removeAttribute('data-nutrium-keyboard');
    };
}
