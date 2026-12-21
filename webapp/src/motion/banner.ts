import {cubicOut, quintOut} from 'svelte/easing';
import {reducedMotion} from './foundation';

// Independent CSS translate preserves renderer-specific horizontal centering.
const returns = new WeakMap<HTMLElement, Animation>();
function offset(node:HTMLElement){
    const value=getComputedStyle(node).translate.split(' ');
    return Number.parseFloat(value[1]||'0')||0;
}
function freeze(node:HTMLElement){
    const y=offset(node);
    returns.get(node)?.cancel();
    returns.delete(node);
    node.style.translate=`0px ${y}px`;
    return y;
}
export function bannerEnter(node:HTMLElement,{duration=280}={}){
    node.removeAttribute('aria-hidden');
    node.inert=false;
    node.style.translate='';
    const transform=getComputedStyle(node).transform;
    const base=transform==='none'?'':transform;
    return {duration:reducedMotion()?0:duration,easing:quintOut,
        css:(t:number)=>`transform:${base} translateY(${-24*(1-t)}px);opacity:${t}`};
}
export function bannerExit(node:HTMLElement,{duration=280}={}){
    node.setAttribute('aria-hidden','true');
    node.inert=true;
    const start=freeze(node);
    const end=start-Math.max(0,node.getBoundingClientRect().bottom-(window.visualViewport?.offsetTop||0)+12);
    return {duration:reducedMotion()?0:duration,easing:cubicOut,
        css:(t:number)=>`translate:0px ${end+(start-end)*t}px;opacity:${Math.min(1,t*3)};pointer-events:none`};
}

/** Attach to the dismiss button, not to the offer's separate action buttons. */
export function swipeBanner(button:HTMLButtonElement,dismiss:()=>void){
    const node=button.closest<HTMLElement>('.app-banner')!;
    let pointer:number|null=null,startX=0,startY=0,lastY=0,lastTime=0,velocity=0,moved=false,base=0;
    let suppress=false;
    const settle=()=>{
        const from=freeze(node);
        node.style.translate='0px 0px';
        if(!reducedMotion()&&Math.abs(from)>1){
            const animation=node.animate([{translate:`0px ${from}px`},{translate:'0px 0px'}],
                {duration:Math.min(220,120+Math.abs(from)*2),easing:'cubic-bezier(.16,1,.3,1)'});
            returns.set(node,animation);
            animation.onfinish=()=>{if(returns.get(node)===animation)returns.delete(node);};
        }
    };
    const down=(e:PointerEvent)=>{
        if(pointer!==null||!e.isPrimary||e.button!==0||button.disabled||node.inert)return;
        pointer=e.pointerId;startX=e.clientX;startY=lastY=e.clientY;lastTime=e.timeStamp;
        velocity=0;moved=false;suppress=false;base=freeze(node);
        try{button.setPointerCapture(pointer);}catch{/* Cancellation still restores the banner. */}
    };
    const move=(e:PointerEvent)=>{
        if(e.pointerId!==pointer)return;
        const dx=e.clientX-startX,dy=e.clientY-startY;
        if(Math.hypot(dx,dy)>6)moved=true;
        const elapsed=e.timeStamp-lastTime;
        if(elapsed>0){velocity=(e.clientY-lastY)/elapsed;lastTime=e.timeStamp;lastY=e.clientY;}
        if(moved)node.style.translate=`0px ${Math.min(0,base+dy)+Math.max(0,base+dy)*.15}px`;
    };
    const end=(e:PointerEvent)=>{
        if(e.pointerId!==pointer)return;
        const dy=e.clientY-startY,dx=e.clientX-startX;
        const vertical=Math.abs(dy)>Math.abs(dx);
        const fast=e.timeStamp-lastTime<100&&velocity<-.45&&dy<-12;
        const accepted=vertical&&(dy<-Math.max(30,Math.min(52,node.offsetHeight*.35))||fast);
        pointer=null;suppress=moved||Math.hypot(dx,dy)>6;
        if(accepted){suppress=true;dismiss();}else settle();
    };
    const cancel=(e:PointerEvent)=>{
        if(e.pointerId!==pointer||e.type==='lostpointercapture'&&e.target!==button)return;
        pointer=null;suppress=true;settle();
    };
    const click=(e:MouseEvent)=>{
        // Keyboard/assistive clicks have detail 0 and remain actionable.
        if(suppress&&e.detail!==0){suppress=false;e.preventDefault();e.stopImmediatePropagation();return;}
        if(!node.inert&&!button.disabled)dismiss();
    };
    button.addEventListener('pointerdown',down);
    button.addEventListener('pointermove',move);
    button.addEventListener('pointerup',end);
    button.addEventListener('pointercancel',cancel);
    button.addEventListener('lostpointercapture',cancel);
    button.addEventListener('click',click);
    return {update(next:()=>void){dismiss=next;},destroy(){
        returns.get(node)?.cancel();returns.delete(node);
        // Reset a partial drag when the controls are replaced in place.
        if(!node.inert)node.style.translate='';
        button.removeEventListener('pointerdown',down);
        button.removeEventListener('pointermove',move);
        button.removeEventListener('pointerup',end);
        button.removeEventListener('pointercancel',cancel);
        button.removeEventListener('lostpointercapture',cancel);
        button.removeEventListener('click',click);
    }};
}
