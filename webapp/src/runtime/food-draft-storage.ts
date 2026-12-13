/** One local, account-generation-scoped draft. Raw attachments never leave the device for storage. */
import type {Food} from './state';
export type LocalFoodDraft = {
  savedAt:number; mode:'capture'|'review'; text:string; photos:File[]; correction:string;
  day?:string; meal:string; started:number; items:Food[]; manual:boolean; group?:{id:string;version:number};
  reviewDate:string; editor?:boolean;editorIndex?:number;editorBefore?:Food|null; amounts?:Record<string,string>; groupVersions?:Record<string,number>;
};
const dbName='nutrium-food-draft';
const maxAge=24*60*60*1000;
let connection:Promise<IDBDatabase>|undefined;
function db(){
  return connection??=new Promise<IDBDatabase>((resolve,reject)=>{
    const req=indexedDB.open(dbName,1);
    req.onupgradeneeded=()=>req.result.createObjectStore('drafts');
    req.onsuccess=()=>resolve(req.result);
    req.onerror=()=>reject(req.error);
  });
}
async function run<T>(mode:IDBTransactionMode,fn:(store:IDBObjectStore)=>IDBRequest<T>):Promise<T>{
  const database=await db();
  return new Promise((resolve,reject)=>{
    const tx=database.transaction('drafts',mode);
    const req=fn(tx.objectStore('drafts'));
    tx.oncomplete=()=>resolve(req.result);
    tx.onerror=()=>reject(tx.error);
    tx.onabort=()=>reject(tx.error);
  });
}
export async function readFoodDraft(key:string):Promise<LocalFoodDraft|null>{
  try{
    const found=await run('readonly',s=>s.get(key)) as LocalFoodDraft|undefined;
    if(found&&Date.now()-found.savedAt>maxAge){await clearFoodDraft(key);return null;}
    return found??null;
  }catch{return null;}
}
export async function writeFoodDraft(key:string,value:LocalFoodDraft){
  if(!key)return;
  try{await run('readwrite',s=>s.put(value,key));}catch{/* Storage may be disabled or full. Server drafts remain available. */}
}
export async function clearFoodDraft(key:string){
  if(!key)return;
  try{await run('readwrite',s=>s.delete(key));}catch{}
}
export async function pruneFoodDrafts(key:string){
  try{
    const database=await db();
    await new Promise<void>((resolve,reject)=>{
      const tx=database.transaction('drafts','readwrite');
      const request=tx.objectStore('drafts').openCursor();
      request.onsuccess=()=>{const cursor=request.result;if(cursor){if(cursor.key!==key||Date.now()-cursor.value.savedAt>maxAge)cursor.delete();cursor.continue();}};
      tx.oncomplete=()=>resolve();tx.onerror=()=>reject(tx.error);tx.onabort=()=>reject(tx.error);
    });
  }catch{}
}
