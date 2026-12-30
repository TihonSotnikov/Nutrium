/** One local, account-generation-scoped draft. Raw attachments never leave the device for storage. */
import type {Food} from './state';
export type LocalFoodDraft = {
  savedAt:number; mode:'capture'|'review'; text:string; photos:File[]; correction:string;
  day?:string; meal:string; started:number; items:Food[]; manual:boolean; group?:{id:string;version:number};
  reviewDate:string; editor?:boolean;editorIndex?:number;editorBefore?:Food|null; amounts?:Record<string,string>; groupVersions?:Record<string,number>;
};
type StoredDraft = LocalFoodDraft & {
  photoBytes?:{name:string;type:string;lastModified:number;bytes:ArrayBuffer}[];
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
    req.onerror=()=>reject(req.error);
    tx.onabort=()=>reject(tx.error);
  });
}
export async function readFoodDraft(key:string):Promise<LocalFoodDraft|null>{
  try{
    const found=await run('readonly',s=>s.get(key)) as StoredDraft|undefined;
    if(found&&Date.now()-found.savedAt>maxAge){await clearFoodDraft(key);return null;}
    if(found?.photoBytes){
      found.photos=found.photoBytes.map(({bytes,name,...options})=>new File([bytes],name,options));
      delete found.photoBytes;
    }
    return found??null;
  }catch{return null;}
}
// Some WebKit stores accept ordinary IndexedDB values but reject File and Blob.
// Only convert on those stores, once per attachment even while the user types.
let usePhotoBytes=false;
const buffers=new WeakMap<File,ArrayBuffer>();
async function encodePhoto(file:File){
  const bytes=buffers.get(file)??await file.arrayBuffer();
  buffers.set(file,bytes);
  return {bytes,name:file.name,type:file.type,lastModified:file.lastModified};
}
async function storeDraft(key:string,value:LocalFoodDraft){
  const put=(draft:StoredDraft)=>run('readwrite',s=>s.put(draft,key));
  if(!usePhotoBytes||!value.photos.length){
    try{await put(value);return;}
    catch(error){
      if(!value.photos.length||!(error instanceof DOMException)||!['UnknownError','DataCloneError'].includes(error.name))throw error;
    }
  }
  const photoBytes=await Promise.all(value.photos.map(encodePhoto));
  await put({...value,photos:[],photoBytes});
  usePhotoBytes=true;
}
// Keep writes ordered. While storage is busy, only the latest pending snapshot
// needs to serialize its attachments. Always execute explicit clears.
let pendingWrite=Promise.resolve();
let revision=0;
export function writeFoodDraft(key:string,value:LocalFoodDraft|null){
  if(!key)return pendingWrite;
  const current=++revision;
  pendingWrite=pendingWrite.then(async()=>{
    try{
      if(!value)await run('readwrite',s=>s.delete(key));
      else if(current===revision)await storeDraft(key,value);
    }catch{/* Storage may be disabled or full. Server drafts remain available. */}
  });
  return pendingWrite;
}
export function clearFoodDraft(key:string){return writeFoodDraft(key,null);}
export async function pruneFoodDrafts(key:string){
  await pendingWrite;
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
