import {tick} from 'svelte';
import {writable} from 'svelte/store';
import {api,fileBase64,sessionVersion,checkSession} from './state';

/** Owns the voice-job lifecycle; the caller owns the editable text and composition. */
export function createVoiceTranscription(options:{append:(text:string)=>void;setTranscribing:(value:boolean)=>void;submit:()=>void}){
    const failure=writable('');
    let failed:{audio:Blob;operation:string;session:number}|undefined;
    let job:string|undefined;
    let request:AbortController|undefined;
    let timer:ReturnType<typeof setTimeout>;
    let sendAfterSpeech=false;

    function release(id:string){
        void api('voice_cancel',{id}).catch(()=>{});
    }
    function clearFailure(){
        failed=undefined;
        failure.set('');
    }
    async function dictate(audio:Blob,operation:string=crypto.randomUUID()) {
        request=new AbortController();
        const {signal}=request, session=sessionVersion();
        clearFailure();
        options.setTranscribing(true);
        function fail(error:unknown){
            if(signal.aborted)return;
            options.setTranscribing(false);
            sendAfterSpeech=false;
            if(session!==sessionVersion())return;
            failed={audio,operation,session};
            failure.set((error as Error).message||'Не удалось распознать голос.');
        }
        async function poll(id:string){
            try {
                const value=await api<{status:string;text?:string;error?:string}>('voice_status',{id},undefined,signal);
                if(signal.aborted)return;
                checkSession(session);
                if(value.status==='processing'){timer=setTimeout(()=>poll(id),700);return;}
                job=undefined;
                release(id);
                if(value.status!=='done'||!value.text){
                    // Only a confirmed failure warrants starting a new job on retry.
                    operation=crypto.randomUUID();
                    throw new Error(value.error||'Не удалось распознать голос.');
                }
                options.append(value.text);
            }catch(e){fail(e);return;}
            options.setTranscribing(false);
            if(sendAfterSpeech){
                sendAfterSpeech=false;
                await tick();
                if(!signal.aborted&&session===sessionVersion())options.submit();
            }
        }
        // Resume an interrupted status check without uploading or paying again.
        if(job)return poll(job);
        try {
            const encoded=await fileBase64(audio);
            if(signal.aborted)return;
            checkSession(session);
            // Stop retries on cancel, but let an in-flight reply release its job.
            const result=await api<{id:string}>('voice_start',{audio:encoded},operation,signal);
            if(signal.aborted){release(result.id);return;}
            job=result.id;
        }catch(e){fail(e);return;}
        return poll(job);
    }
    function retry(){
        if(!failed)return;
        if(failed.session!==sessionVersion()){cancel();return;}
        return dictate(failed.audio,failed.operation);
    }
    function setSendAfterSpeech(value:boolean){sendAfterSpeech=value;}
    function cancel(){
        request?.abort();request=undefined;sendAfterSpeech=false;clearTimeout(timer);options.setTranscribing(false);
        clearFailure();
        if(job){release(job);job=undefined;}
    }
    function startRecording(){if(failed)cancel();}
    return {dictate,setSendAfterSpeech,cancel,startRecording,failure,retry};
}
