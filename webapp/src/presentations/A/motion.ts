import { cubicOut, quintOut } from 'svelte/easing';
import { fade, fly } from 'svelte/transition';
import { neutralMotion, reducedMotion, type MotionProfile } from '../../motion/foundation';

export const motion = {
    ...neutralMotion,
    navigation: { duration: 175, easing: 'cubic-bezier(.19,.85,.29,1)' },
    navigationFrames: [
        { opacity: 0.84, transform: 'translateY(4px)' },
        { opacity: 1, transform: 'translateY(0)' },
    ],
    settle: { duration: 190, easing: 'cubic-bezier(.19,.85,.29,1)', fill: 'forwards' },
    sheetClose: { duration: 155, easing: 'cubic-bezier(.44,0,.92,.6)', fill: 'forwards' },
    sheetReturn: { duration: 210, easing: 'cubic-bezier(.19,.85,.29,1)' },
    bannerDuration: 240,
} satisfies MotionProfile;

export function sheetIn(node: HTMLElement) {
    return fly(node, { y: 22, opacity: 1, duration: reducedMotion() ? 0 : 225, easing: quintOut });
}

export function scrimFade(node: HTMLElement) {
    return fade(node, { duration: reducedMotion() ? 0 : 145, easing: cubicOut });
}
