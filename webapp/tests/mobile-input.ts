import type {Page} from '@playwright/test';

// The Chromium suite already launches with fake capture devices. The optional
// WebKit run needs its own local video and silent audio sources.
export async function syntheticWebKitMedia(page: Page) {
    if (page.context().browser()?.browserType().name() !== 'webkit') return;
    await page.addInitScript(() => {
        Object.defineProperty(navigator, 'mediaDevices', {value: {
            enumerateDevices: async () => [],
            async getUserMedia(constraints: MediaStreamConstraints) {
                if (!constraints.video) return new AudioContext().createMediaStreamDestination().stream;
                const canvas = document.createElement('canvas');
                const context = canvas.getContext('2d')!;
                const stream = canvas.captureStream(10);
                function paint() {
                    if (!stream.active) return;
                    context.fillStyle = '#52754b';
                    context.fillRect(0, 0, canvas.width, canvas.height);
                    requestAnimationFrame(paint);
                }
                paint();
                return stream;
            },
        }});
    });
}

type Point = {x: number; y: number};
type Phase = 'touchStart' | 'touchMove' | 'touchEnd' | 'touchCancel';

// WebKit exposes taps but no CDP drag injection. DOM touches exercise the
// app's gesture handlers only. Native scrolling is checked separately.
export async function touchInput(page: Page) {
    if (page.context().browser()?.browserType().name() === 'chromium') {
        const cdp = await page.context().newCDPSession(page);
        return {
            native: true,
            send: (type: Phase, point?: Point) => cdp.send('Input.dispatchTouchEvent', {type, touchPoints: point ? [point] : []}),
            detach: () => cdp.detach(),
        };
    }
    const contact = await page.evaluateHandle(() => {
        let target: Element, touch: {identifier: number; clientX: number; clientY: number; target: Element};
        return (type: Phase, point?: Point) => {
            if (type === 'touchStart') target = document.elementFromPoint(point!.x, point!.y)!;
            if (point) touch = {identifier: 1, clientX: point.x, clientY: point.y, target};
            const touches = point ? [touch] : [];
            target.dispatchEvent(Object.assign(new Event(type.toLowerCase(), {bubbles: true, cancelable: true}),
                {touches, targetTouches: touches, changedTouches: [touch]}));
        };
    });
    return {
        native: false,
        send: (type: Phase, point?: Point) => contact.evaluate((fire, event) => fire(event.type, event.point), {type, point}),
        detach: () => contact.dispose(),
    };
}
