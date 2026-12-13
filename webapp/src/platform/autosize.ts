/** Shared textarea geometry. Keep presentation minimum heights, but allow
 * content to grow up to a viewport-relative cap, leaving room for controls. */
export function autosize(node:HTMLTextAreaElement,_value?:string){
    let frame=0;
    let width=-1;
    const viewport=window.visualViewport;
    function fit(){
        if(!node.isConnected||!node.clientWidth)return;
        const style=getComputedStyle(node);
        const border=(parseFloat(style.borderTopWidth)||0)+(parseFloat(style.borderBottomWidth)||0);
        const padding=(parseFloat(style.paddingTop)||0)+(parseFloat(style.paddingBottom)||0);
        const min=parseFloat(style.minHeight)||0;
        const visible=parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--visible-height'))||window.innerHeight;
        // A scrollable parent still exposes its other controls; long fields
        // must not consume the entire visible area (especially with keyboard).
        const cap=Math.max(min,Math.floor(visible*0.58));
        node.style.resize='none';
        node.style.maxHeight=cap+'px';
        node.style.overflowY='hidden';
        node.style.height='auto';
        const content=node.scrollHeight+(style.boxSizing==='border-box'?border:-padding);
        node.style.height=Math.min(cap,Math.max(min,content))+'px';
        node.style.overflowY=content>cap?'auto':'hidden';
        width=node.clientWidth;
    }
    function schedule(){cancelAnimationFrame(frame);frame=requestAnimationFrame(fit);}
    const observer=new ResizeObserver(()=>{if(node.clientWidth!==width)schedule();});
    observer.observe(node);
    node.addEventListener('input',schedule);
    window.addEventListener('resize',schedule);
    viewport?.addEventListener('resize',schedule);
    schedule();
    return {update:schedule,destroy(){
        cancelAnimationFrame(frame);observer.disconnect();
        node.removeEventListener('input',schedule);
        window.removeEventListener('resize',schedule);
        viewport?.removeEventListener('resize',schedule);
    }};
}
