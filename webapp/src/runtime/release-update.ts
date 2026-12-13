// A release check must never interfere with a user's unfinished work or
// prevent startup when the network or an older server is unavailable.
const versioned=(value:unknown):value is string=>typeof value==='string'&&/^[a-f0-9]{64}$/.test(value);

export function createReleaseUpdater(current:string,canReload:()=>boolean,notify:(message:string)=>void){
    let pending='',checking=false,stopped=false,reloading=false,notified='';
    let controller:AbortController|undefined;
    function apply(){
        if(stopped||reloading||!pending||document.visibilityState!=='visible')return false;
        const url=new URL(location.href);
        // A stale proxy/WebView must not cause an infinite reload loop.
        if(url.searchParams.get('reload')===pending){
            if(notified!==pending){notified=pending;notify('Не удалось обновить приложение. Откройте Nutrium заново через Telegram.');}
            return false;
        }
        if(!canReload()){
            if(notified!==pending){notified=pending;notify('Доступно обновление. Оно установится после завершения текущего действия.');}
            return false;
        }
        url.searchParams.set('release',pending);
        url.searchParams.set('reload',pending);
        reloading=true;
        location.replace(url.href);
        return true;
    }
    async function check(){
        if(reloading)return true;
        if(!versioned(current)||stopped||checking||document.visibilityState!=='visible')return false;
        checking=true;
        const request=new AbortController();
        controller=request;
        const timer=window.setTimeout(()=>request.abort(),4000);
        try{
            const response=await fetch('/release',{cache:'no-store',signal:request.signal});
            if(response.ok){
                const result=await response.json();
                if(versioned(result.release))pending=result.release===current?'':result.release;
            }
        }catch{/* Offline or an older deployment: retry on the next activation. */}
        finally{clearTimeout(timer);checking=false;controller=undefined;}
        return apply();
    }
    function destroy(){stopped=true;controller?.abort();}
    return {check,apply,destroy};
}
