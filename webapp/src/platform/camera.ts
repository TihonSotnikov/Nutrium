import {tick} from 'svelte';
import {readonly,writable} from 'svelte/store';
import {telegram} from '../runtime/state';

/** Owns camera permissions, stream, zoom, captured photo and cleanup. */
export function createCamera(){
    type ZoomRange={min:number;max:number;step?:number};
    type CameraCapabilities=MediaTrackCapabilities&{zoom?:ZoomRange;focusMode?:string[]};
    type CameraSettings=MediaTrackSettings&{zoom?:number};
    type CameraConstraints=MediaTrackConstraintSet&{zoom?:number;focusMode?:string};
    let video:HTMLVideoElement;
    let stream:MediaStream|null=null;
    let devices:MediaDeviceInfo[]=[];
    let activeId='';
    let zoomRange:ZoomRange|null=null;
    let zoom=1;
    let videoWidth=0,videoHeight=0;
    let zoomBusy=false;
    let loading=true,ready=false,shooting=false;
    let error='';
    let request=0;
    let destroyed=false;
    let photo:File|null=null;
    let previewUrl='';
    const snapshot=()=>({devices,activeId,zoomRange,zoom,videoWidth,videoHeight,zoomBusy,loading,ready,shooting,error,photo,previewUrl});
    const state=writable(snapshot());
    const publish=()=>state.set(snapshot());
    function attachVideo(node:HTMLVideoElement){video=node;return {destroy(){release();}};}


    function release(){
        ready=false;zoomRange=null;zoomBusy=false;zoom=1;
        stream?.getTracks().forEach(track=>track.stop());
        stream=null;
        if(video)video.srcObject=null;publish();
    }
    function clearPreview(){
        if(previewUrl)URL.revokeObjectURL(previewUrl);
        previewUrl='';photo=null;publish();
    }
    function cameraFailed(){
        ++request;release();loading=false;shooting=false;
        error='Не удалось открыть камеру. Проверьте разрешения или воспользуйтесь другим способом.';publish();
    }
    async function start(deviceId?:string){
        const id=++request;
        release();loading=true;error='';shooting=false;publish();
        try{
            const granted=await navigator.mediaDevices.getUserMedia({
                audio:false,
                video:{width:{ideal:1920},height:{ideal:1440},...(deviceId?{deviceId:{exact:deviceId}}:{facingMode:{ideal:'environment'}})}
            });
            if(destroyed||id!==request||document.hidden||telegram?.isActive===false){granted.getTracks().forEach(track=>track.stop());if(id===request&&!destroyed)cameraFailed();return;}
            stream=granted;
            const track=stream.getVideoTracks()[0];
            if(!track)throw new Error('No video track');
            track.addEventListener('ended',()=>{if(id===request&&!destroyed)cameraFailed();},{once:true});
            activeId=track.getSettings().deviceId||deviceId||'';
            let capabilities:CameraCapabilities|undefined;
            try{capabilities=track.getCapabilities?.() as CameraCapabilities|undefined;}catch{/* Basic capture still works. */}
            if(capabilities?.zoom&&Number.isFinite(capabilities.zoom.min)&&Number.isFinite(capabilities.zoom.max)&&capabilities.zoom.max>capabilities.zoom.min){
                zoomRange=capabilities.zoom;
                zoom=(track.getSettings() as CameraSettings).zoom??Math.max(zoomRange.min,Math.min(1,zoomRange.max));
            }
            if(capabilities?.focusMode?.includes('continuous')){
                const focus:CameraConstraints={focusMode:'continuous'};
                void track.applyConstraints({advanced:[focus]}).catch(()=>{});
            }
            publish();await tick();
            if(id!==request||destroyed)return;
            if(!video)throw new Error('Video element is not attached');
            video.srcObject=granted;
            await video.play();
            if(id!==request||destroyed)return;
            loading=false;updateFrame();
            // Some Android WebViews expose only the logical rear camera, others
            // expose several physical devices. Do not invent focal lengths.
            void navigator.mediaDevices.enumerateDevices?.().then(list=>{
                if(id===request&&!destroyed){devices=list.filter(d=>d.kind==='videoinput'&&d.deviceId);publish();}
            }).catch(()=>{});
        }catch{
            if(id===request&&!destroyed)cameraFailed();
        }
    }
    async function setZoom(value:number){
        const track=stream?.getVideoTracks()[0],range=zoomRange;
        if(!track||zoomBusy)return;
        if(!range){zoom=Math.max(1,Math.min(3,value));publish();return;}
        zoomBusy=true;publish();
        try{
            const constraint:CameraConstraints={zoom:Math.max(range.min,Math.min(range.max,value))};
            await track.applyConstraints({advanced:[constraint]});
            if(stream?.getVideoTracks()[0]===track)zoom=(track.getSettings() as CameraSettings).zoom??zoom;
        }catch{
            if(stream?.getVideoTracks()[0]===track){zoomRange=null;zoom=1;}
        }finally{if(stream?.getVideoTracks()[0]===track)zoomBusy=false;publish();}
    }
    function updateFrame(){
        videoWidth=video.videoWidth;videoHeight=video.videoHeight;
        ready=!!stream&&videoWidth>0&&videoHeight>0;publish();
    }
    async function takePhoto(){
        if(!ready||shooting||zoomBusy||photo||!video.videoWidth)return;
        const id=request;
        shooting=true;publish();
        try{
            const canvas=document.createElement('canvas');
            const digital=zoomRange?1:zoom;
            canvas.width=Math.max(1,Math.round(video.videoWidth/digital));
            canvas.height=Math.max(1,Math.round(video.videoHeight/digital));
            const context=canvas.getContext('2d');
            if(!context)throw new Error('No canvas context');
            context.drawImage(video,(video.videoWidth-canvas.width)/2,(video.videoHeight-canvas.height)/2,canvas.width,canvas.height,0,0,canvas.width,canvas.height);
            const blob=await new Promise<Blob|null>(resolve=>canvas.toBlob(resolve,'image/jpeg',.92));
            if(destroyed||id!==request)return;
            if(!blob?.size||blob.size>12*1024*1024)throw new Error('Invalid photo');
            photo=new File([blob],'nutrium-photo.jpg',{type:'image/jpeg'});
            previewUrl=URL.createObjectURL(photo);
            shooting=false;publish();
        }catch{
            if(id===request&&!destroyed){shooting=false;error='Не удалось сделать снимок. Попробуйте ещё раз.';publish();}
        }
    }
    function retake(){clearPreview();}
    function openExternal(picker:()=>void){
        ++request;release();picker();
    }
    function pause(){
        if(!stream&&!loading)return;
        ++request;
        loading=false;shooting=false;error='Камера приостановлена.';
        release();
    }
    function visibilityChanged(){if(document.hidden)pause();}
    document.addEventListener('visibilitychange',visibilityChanged);
    window.addEventListener('pagehide',pause);
    telegram?.onEvent?.('deactivated',pause);
    function destroy(){
        document.removeEventListener('visibilitychange',visibilityChanged);
        window.removeEventListener('pagehide',pause);
        telegram?.offEvent?.('deactivated',pause);
        destroyed=true;++request;release();clearPreview();
    }
    return {state:readonly(state),attachVideo,start,setZoom,updateFrame,takePhoto,retake,openExternal,destroy};
}
