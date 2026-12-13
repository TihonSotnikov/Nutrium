import {tick} from 'svelte';
import {api,fileBase64,sessionVersion,checkSession} from './state';

/** Owns the voice-job lifecycle; the caller owns the editable text and composition. */
export function createVoiceTranscription(options:{append:(text:string)=>void;setTranscribing:(value:boolean)=>void;submit:()=>void;reportError:(message:string)=>void}){
    let job:string|undefined;
    let epoch=0;
    let timer:ReturnType<typeof setTimeout>;
    let sendAfterSpeech=false;
    async function dictate(audio:Blob) {
        const request=++epoch, session=sessionVersion();
        options.setTranscribing(true);
        try {
            const result=await api<{id:string}>('voice_start',{audio:await fileBase64(audio)});
            if(request!==epoch) { void api('voice_cancel',{id:result.id}).catch(()=>{}); return; }
            job=result.id;
            const poll=async()=>{
                try {
                    const value=await api<{status:string;text?:string;error?:string}>('voice_status',{id:result.id});
                    if(request!==epoch)return;
                    checkSession(session);
                    if(value.status==='processing'){timer=setTimeout(poll,700);return;}
                    if(value.status!=='done'||!value.text)throw new Error(value.error||'Не удалось распознать голос.');
                    options.append(value.text);
                    options.setTranscribing(false);
                    job=undefined;
                    void api('voice_cancel',{id:result.id}).catch(()=>{});
                    if(sendAfterSpeech){sendAfterSpeech=false;await tick();if(request===epoch)options.submit();}
                }catch(e){if(request===epoch){options.setTranscribing(false);sendAfterSpeech=false;options.reportError((e as Error).message);}}
            };
            await poll();
        }catch(e){if(request===epoch){options.setTranscribing(false);sendAfterSpeech=false;options.reportError((e as Error).message);}}
    }
    function setSendAfterSpeech(value:boolean){sendAfterSpeech=value;}
    function cancel(){
        ++epoch;sendAfterSpeech=false;clearTimeout(timer);options.setTranscribing(false);
        if(job){void api('voice_cancel',{id:job}).catch(()=>{});job=undefined;}
    }
    return {dictate,setSendAfterSpeech,cancel};
}
