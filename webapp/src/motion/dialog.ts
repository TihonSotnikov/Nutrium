import {cubicOut} from 'svelte/easing';
import {reducedMotion} from './foundation';

/** Fade the whole layer together. The local Svelte transition never keeps
 * an old renderer mounted during an appearance switch. */
export function dialogFade(node:HTMLElement){
    let previous=0;
    return {
        duration:reducedMotion()?0:180,
        easing:cubicOut,
        css:(t:number)=>`opacity:${t}`,
        tick:(t:number)=>{
            if(t<previous)node.setAttribute('aria-hidden','true');
            else if(t>previous)node.removeAttribute('aria-hidden');
            previous=t;
        },
    };
}
