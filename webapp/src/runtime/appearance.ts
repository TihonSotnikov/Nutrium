import {readonly,writable,type Readable} from 'svelte/store';
import type {Component} from 'svelte';
import type {RendererRuntime} from './contract';
import type {NativeChrome} from '../platform/chrome';
import type {MotionProfile} from '../motion/foundation';

export const designIds=['A','B','C','D'] as const;
export type DesignId=typeof designIds[number];
export type RendererId='neutral'|DesignId|'proof';
export interface RendererDefinition {
    component:Component<{runtime:RendererRuntime}>;
    chrome:NativeChrome;
    motion:MotionProfile;
}
export type RendererLoader=()=>Promise<RendererDefinition>;
export type RendererRegistry=Partial<Record<RendererId,RendererLoader>>;
export type SwitchResult='switched'|'unchanged'|'unavailable'|'blocked'|'superseded'|'failed';
export interface AppearanceState {
    active:RendererId;
    pending:RendererId|null;
    failed:RendererId|null;
    available:readonly DesignId[];
}
export interface Appearance {
    state:Readable<AppearanceState>;
    select(id:DesignId):Promise<SwitchResult>;
}
/** Load before committing; the latest request wins, and a failed load keeps the current renderer. */
export function createAppearanceHost(registry:RendererRegistry,canSwitch:()=>boolean,commit:(id:RendererId,definition:RendererDefinition,activate:()=>boolean)=>unknown){
    let active:RendererId='neutral', revision=0, committing=false;
    let state:AppearanceState={active,pending:null,failed:null,available:designIds.filter(id=>!!registry[id])};
    const view=writable(state);
    function update(value:Partial<AppearanceState>){state={...state,...value};view.set(state);}
    async function switchTo(id:RendererId,allowed=()=>true):Promise<SwitchResult>{
        if(committing)return 'blocked';
        const request=++revision;
        if(id===active){update({pending:null,failed:null});return 'unchanged';}
        const load=registry[id];
        if(!load){update({pending:null,failed:id});return 'unavailable';}
        if(!allowed()||!canSwitch()){update({pending:null,failed:null});return 'blocked';}
        update({pending:id,failed:null});
        let definition:RendererDefinition;
        try{definition=await load();}
        catch{if(request!==revision)return 'superseded';update({pending:null,failed:id});return 'failed';}
        if(request!==revision)return 'superseded';
        if(!allowed()||!canSwitch()){update({pending:null,failed:null});return 'blocked';}
        // Commit only one mounted renderer at a time; the host and stores survive.
        committing=true;
        const previous=active;
        let activated=false;
        const activate=()=>{
            if(activated)return true;
            if(request!==revision||!allowed()||!canSwitch())return false;
            activated=true;active=id;update({active,pending:id,failed:null});return true;
        };
        try{
            await commit(id,definition,activate);
            if(activated){update({pending:null,failed:null});return 'switched';}
            if(request!==revision)return 'superseded';
            update({pending:null,failed:null});return 'blocked';
        }
        catch{
            // The mounted renderer already changed if activation succeeded.
            if(activated){update({pending:null,failed:null});return 'switched';}
            active=previous;update({active,pending:null,failed:id});return 'failed';
        }
        finally{committing=false;}
    }
    function invalidate(){revision++;update({pending:null,failed:null});}
    return {state:readonly(view),switchTo,invalidate};
}
