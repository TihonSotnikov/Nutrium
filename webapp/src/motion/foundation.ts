/** Shared timing and gesture mechanics; renderers choose the visual expression. */
export interface MotionProfile {
    navigation: KeyframeAnimationOptions;
    settle: KeyframeAnimationOptions;
    sheetClose: KeyframeAnimationOptions;
    sheetReturn: KeyframeAnimationOptions;
    bannerDuration: number;
    navigationFrames: Keyframe[];
}
export const neutralMotion: MotionProfile = {
    navigation: {duration:140,easing:'ease-out'},
    settle: {duration:160,easing:'ease-out',fill:'forwards'},
    sheetClose: {duration:160,easing:'ease-in',fill:'forwards'},
    sheetReturn: {duration:150,easing:'ease-out'},
    bannerDuration:180,
    navigationFrames:[{opacity:.85},{opacity:1}],
};
export const reducedMotion = () => matchMedia('(prefers-reduced-motion: reduce)').matches;
export const gestureThresholds = {intent:10,flick:46,commit:65,sheetCommit:80,edge:24} as const;
export function animateSurface(node:HTMLElement, frames:Keyframe[], timing:KeyframeAnimationOptions){
    return node.animate(frames,{...timing,duration:reducedMotion()?0:timing.duration});
}
