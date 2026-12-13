import {reducedMotion} from './foundation';

/** Morph only between capture states. Ordinary typing, scrolling and viewport
 * changes remain native layout; no composer height survives recognition. */
export function captureResize(node:HTMLElement,state:string){
    let height=node.offsetHeight;
    let animation:Animation|undefined;
    let revision=0;
    const stop=()=>{
        ++revision;
        animation?.cancel();
        animation=undefined;
        height=node.offsetHeight;
    };
    const observer=new ResizeObserver(()=>{
        if(!animation)height=node.offsetHeight;
    });
    observer.observe(node);
    const viewport=window.visualViewport;
    viewport?.addEventListener('resize',stop);
    window.addEventListener('resize',stop);
    return {
        update(next:string){
            if(next===state)return;
            state=next;
            const from=animation?node.offsetHeight:height;
            animation?.cancel();
            animation=undefined;
            const token=++revision;
            // All conditional children must be committed before measuring.
            queueMicrotask(()=>{
                if(token!==revision||!node.isConnected)return;
                const to=node.offsetHeight;
                height=to;
                if(!from||Math.abs(from-to)<2||reducedMotion())return;
                const active=node.animate([{height:from+'px'},{height:to+'px'}],{
                    duration:240,easing:'cubic-bezier(.2,.8,.2,1)',fill:'both',
                });
                animation=active;
                active.onfinish=()=>{
                    if(animation!==active)return;
                    animation=undefined;
                    active.cancel();
                    height=node.offsetHeight;
                };
            });
        },
        destroy(){
            stop();
            observer.disconnect();
            viewport?.removeEventListener('resize',stop);
            window.removeEventListener('resize',stop);
        },
    };
}
