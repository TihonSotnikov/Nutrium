import type {MotionProfile} from '../../motion/foundation';

const settleEase='cubic-bezier(.2,.82,.22,1)';

export const ledgerMotion: MotionProfile = {
    navigation: {duration:185, easing:settleEase},
    navigationFrames:[{opacity:.82, transform:'translateY(4px)'},{opacity:1, transform:'translateY(0)'}],
    settle: {duration:190, easing:settleEase, fill:'forwards'},
    sheetClose: {duration:175, easing:'cubic-bezier(.45,0,.8,.45)', fill:'forwards'},
    sheetReturn: {duration:220, easing:settleEase},
    bannerDuration:190,
};
