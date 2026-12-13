import {reducedMotion} from './foundation';

/** Reversible disclosure with immediate accessibility state and no retained
 * height after the animation, so edits and viewport changes still reflow. */
export function disclosureMotion(node:HTMLElement,expanded:boolean){
    let animation:Animation|undefined;
    const apply=(open:boolean,animate:boolean)=>{
        const height=node.hidden?0:node.getBoundingClientRect().height;
        const opacity=node.hidden?0:Number(getComputedStyle(node).opacity);
        animation?.cancel();animation=undefined;
        node.inert=!open;
        node.setAttribute('aria-hidden',String(!open));
        if(!animate||reducedMotion()){node.hidden=!open;return;}
        node.hidden=false;
        const full=node.getBoundingClientRect().height;
        const target=open?full:0;
        const fraction=Math.min(1,Math.abs(target-height)/Math.max(1,full));
        const duration=(open?225:185)*Math.sqrt(fraction);
        if(Math.abs(target-height)<1){node.hidden=!open;return;}
        const active=node.animate([{height:height+'px',overflow:'hidden',opacity},{height:target+'px',overflow:'hidden',opacity:open?1:0}],{duration,easing:getComputedStyle(node).getPropertyValue('--disclosure-ease').trim()||'cubic-bezier(.2,.8,.2,1)',fill:'both'});
        animation=active;
        active.onfinish=()=>{
            if(animation!==active)return;
            node.hidden=!open;animation=undefined;active.cancel();
        };
    };
    apply(expanded,false);
    return {update(open:boolean){if(open===expanded)return;expanded=open;apply(open,true);},destroy(){animation?.cancel();}};
}
