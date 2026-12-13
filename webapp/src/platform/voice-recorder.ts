import {readonly,writable} from 'svelte/store';

/** Owns microphone permissions, recording, waveform sampling and resource cleanup. */
export function createVoiceRecorder(options:{disabled:()=>boolean;onAudio:(audio:Blob)=>void;reportError:(message:string)=>void}){
    let recording=false,levels:number[]=[],waveOffset=0;
    let context:AudioContext|null=null;let levelFrame=0;
    const state=writable({recording,levels,waveOffset});
    const publish=()=>state.set({recording,levels,waveOffset});
    let active: MediaRecorder | null = null;
    let stream: MediaStream | null = null;
    let epoch = 0;
    let pending = false;
    let timer: ReturnType<typeof setInterval> | undefined;

    function release() {
        clearInterval(timer);cancelAnimationFrame(levelFrame);
        if(context)void context.close().catch(()=>{});context=null;levels=[];waveOffset=0;
        stream?.getTracks().forEach(track => track.stop());
        stream = null;publish();
    }

    function stop() {
        if (pending) {
            epoch++;
            pending = recording = false;
            release();
            return false;
        } else if (active?.state === 'recording') {
            active.stop();
            release();
            return true;
        }
        return false;
    }

    function cancel() {
        epoch++;
        if (active?.state === 'recording') active.stop();
        release();
        active = null;
        pending = recording = false;publish();
    }

    async function start() {
        if (options.disabled() || recording || pending) return;
        pending = recording = true;publish();
        const request = ++epoch;
        try {
            const granted = await navigator.mediaDevices.getUserMedia({audio: true});
            if (request !== epoch || document.hidden) {
                granted.getTracks().forEach(track => track.stop());
                if (request === epoch) cancel();
                return;
            }
            stream = granted;
            try {
                context=new AudioContext();
                const analyser=context.createAnalyser();
                analyser.fftSize=256;
                context.createMediaStreamSource(granted).connect(analyser);
                void context.resume().catch(()=>{});
                if(request!==epoch)return;
                const samples=new Float32Array(analyser.fftSize);
                const sampleInterval=100;
                // One extra sample enters from the right as the track advances.
                levels=Array(25).fill(0);
                let smoothed=0;
                let lastSample=performance.now();
                const updateLevel=(time:number)=>{
                    const elapsed=Math.max(0,time-lastSample);
                    if(elapsed>=sampleInterval){
                        lastSample=time-elapsed%sampleInterval;
                        analyser.getFloatTimeDomainData(samples);
                        const rms=Math.sqrt(samples.reduce((sum,v)=>sum+v*v,0)/samples.length);
                        smoothed=.6*smoothed+.4*Math.min(1,rms*8);
                        levels=[...levels.slice(1),smoothed];
                    }
                    waveOffset=Math.max(0,(time-lastSample)/sampleInterval);
                    publish();levelFrame=requestAnimationFrame(updateLevel);
                };
                levelFrame=requestAnimationFrame(updateLevel);
            } catch {/* Recording remains available if Web Audio is unavailable. */}
            if(request!==epoch)return;
            const mimeType = ['audio/ogg;codecs=opus', 'audio/webm;codecs=opus', 'audio/mp4']
                .find(type => MediaRecorder.isTypeSupported(type));
            const recorder = new MediaRecorder(granted, mimeType ? {mimeType} : undefined);
            active = recorder;
            const parts: Blob[] = [];
            recorder.ondataavailable = event => {
                if (event.data.size) parts.push(event.data);
            };
            recorder.onerror = () => {
                if (request === epoch) {
                    cancel();
                    options.reportError('Не удалось записать голос. Попробуйте ещё раз или используйте текст.');
                }
            };
            recorder.onstop = () => {
                granted.getTracks().forEach(track => track.stop());
                if (request !== epoch) return;
                release();
                active = null;
                recording = pending = false;publish();
                const result = new Blob(parts, {type: recorder.mimeType});
                if (result.size) options.onAudio(result);
                else options.reportError('Аудиозапись пуста. Попробуйте ещё раз.');
            };
            recorder.start();
            pending = false;
            const started = performance.now();
            timer = setInterval(() => {
                if (performance.now() - started >= 120000) stop();
            }, 200);
        } catch {
            if (request === epoch) {
                cancel();
                options.reportError('Не удалось получить доступ к микрофону. Проверьте разрешения или используйте текст.');
            }
        }
    }

    function interrupt() {
        if (document.hidden) stop();
    }
    document.addEventListener('visibilitychange',interrupt);
    function destroy(){document.removeEventListener('visibilitychange',interrupt);cancel();}
    return {state:readonly(state),start,stop,cancel,destroy};
}
