/** Intent arbitration and click suppression for removable entries. */
export function createSwipe(options:{removable:()=>boolean;allowButton:()=>boolean;offset:(px:number)=>void;remove:()=>void}){
    let pointer:number|null=null;
    let x=0,y=0,tracking=false,suppressClick=false;
    function start(e:PointerEvent){
        if(!e.isPrimary||pointer!==null||e.button!==0)return;
        suppressClick=false;
        const target=e.target as Element;
        if(!options.removable()||target.closest(options.allowButton()?'input,textarea,select,summary,[contenteditable]':'input,textarea,select,button,summary,[contenteditable]'))return;
        // Native text selection on a mouse drag can turn the next swipe into
        // a browser drag-and-drop operation and cancel its pointer stream.
        // Leave interactive controls and native vertical touch scrolling alone.
        if(e.pointerType==='mouse'&&!target.closest('button,a,label'))e.preventDefault();
        pointer=e.pointerId;x=e.clientX;y=e.clientY;
    }
    function move(e:PointerEvent){
        if(pointer!==e.pointerId)return;
        const dx=e.clientX-x,dy=e.clientY-y;
        if(!tracking){
            if(Math.abs(dy)>12&&Math.abs(dy)>=Math.abs(dx)){reset();return;}
            if(Math.abs(dx)<=12||Math.abs(dx)<=Math.abs(dy))return;
            (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
            tracking=suppressClick=true;
        }
        // Once locked, follow reversals through zero. Add resistance only
        // beyond the removal threshold so intent and feedback stay aligned.
        const excess=Math.max(0,Math.abs(dx)-72);
        options.offset(excess?Math.sign(dx)*(72+48*excess/(48+excess)):dx);
    }
    function end(e:PointerEvent){
        if(pointer!==e.pointerId)return;
        const excluded=tracking&&Math.abs(e.clientX-x)>72;
        reset();
        if(excluded&&options.removable())options.remove();
    }
    function clicked(e:MouseEvent){
        if(suppressClick&&e.detail!==0){e.preventDefault();e.stopPropagation();suppressClick=false;}
    }
    function reset(e?:PointerEvent){
        // Implicit touch capture can transfer from a child to the card.
        if(e&&(pointer!==e.pointerId||e.type==='lostpointercapture'&&e.target!==e.currentTarget))return;
        pointer=null;
        if(tracking)options.offset(0);
        tracking=false;
    }
    return {start,move,end,clicked,reset};
}
