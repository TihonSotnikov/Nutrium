import {neutralMotion, type MotionProfile} from '../../motion/foundation';

export const emphasized = 'cubic-bezier(.16, 1, .3, 1)';

export const motion: MotionProfile = {
    ...neutralMotion,
    navigation: {duration: 210, easing: emphasized},
    navigationFrames: [
        {opacity: .84, transform: 'translateY(5px)'},
        {opacity: 1, transform: 'translateY(0)'},
    ],
    settle: {duration: 165, easing: emphasized, fill: 'forwards'},
    sheetClose: {duration: 175, easing: 'cubic-bezier(.33, 0, .67, 1)', fill: 'forwards'},
    sheetReturn: {duration: 235, easing: emphasized},
    bannerDuration: 200,
};
