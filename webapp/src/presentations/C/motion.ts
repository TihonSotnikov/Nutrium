import {neutralMotion, type MotionProfile} from '../../motion/foundation';

const decelerate = 'cubic-bezier(.18,.76,.24,1)';

export const motion: MotionProfile = {
    ...neutralMotion,
    navigation: {duration:175, easing:decelerate},
    navigationFrames: [{opacity:.86, transform:'translateY(5px)'}, {opacity:1, transform:'translateY(0)'}],
    settle: {duration:175, easing:decelerate, fill:'forwards'},
    sheetClose: {duration:170, easing:'cubic-bezier(.36,0,.7,1)', fill:'forwards'},
    sheetReturn: {duration:200, easing:decelerate},
    bannerDuration:190,
};
