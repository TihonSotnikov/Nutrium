<script lang="ts">
 import type {RendererRuntime,VoiceControlPort,MealSettingsPort,AdminPanelPort} from './contract';
 import {createAppearanceHost,designIds,type DesignId,type SwitchResult,type RendererId,type RendererDefinition,type RendererRegistry} from './appearance';
 import {neutralMotion,reducedMotion,animateSurface,gestureThresholds,captureScreen,type ScreenPreview} from '../motion/foundation';
 import {neutralChrome,startupChrome,syncNativeChrome} from '../platform/chrome';
 import Startup from './Startup.svelte';
 import DatePicker from './DatePicker.svelte';
 import {openDatePickerKey,type DateChoice} from './date-picker';
 import {observeViewport} from '../platform/viewport';
 import Neutral from '../presentations/neutral/Renderer.svelte';
 import {beforeUpdate,onMount,setContext,tick} from 'svelte';
 import {get, writable, readonly} from 'svelte/store';
 import {privacyOnly,activeDraft,ambiguous,api,connectionWaiting,recognitionWaiting,recognitionInterrupted,stopRecognitionWaiting,draftStorageKey,sessionEpoch,sessionVersion,checkSession,UncertainOperationError,recoverOperation,back,blankFood,canonicalBasis,boot,busy,currentDay,failure,fileBase64,navigate,number,perform,refresh,round,nutritionDisplay,fullDate,screen,selectDay,stack,telegram,total,type Bootstrap,type Diary,type Day,type Draft,type Entry,type Food,type HistoryPoint,type Meal,type Screen} from './state';
 import {goals,labels,metrics,survey,units} from './copy';
 import {SURVEY_CONFLICT} from './weekly-survey';
 import {captureDiagnostics,technicalEvent,telegramDeviceDetails,type FeedbackDiagnostics} from './diagnostics';
 import {createReleaseUpdater} from './release-update';
 import {sampleReport,type Report} from './report';
 import {dateLabel,mealGroup} from './diary-model';
 import type {RecentFood} from './state';
 import {readFoodDraft,writeFoodDraft,clearFoodDraft,pruneFoodDrafts,type LocalFoodDraft} from './food-draft-storage';
 import {calorieBudgets,clockText,defaultPreferences,localMeal,orderedPeriods,type MealPlan,type SetupPreferences} from './meal-plan';
 import {age,deviceZone,validZone,questionnaireSteps,resumeQuestionnaireStep,validateStep,cleanProfile,profileRows} from './profile-flow';
 const displayScreen=writable<Screen>('welcome');
 const hasDialog=writable<boolean>(false);
 let dateChoice: DateChoice | null = null;
 setContext(openDatePickerKey, (choice: DateChoice) => dateChoice = choice);
 function dismissDatePicker(){
   const trigger=dateChoice?.trigger;
   dateChoice=null;
   if(trigger)void tick().then(()=>{if(!dateChoice&&trigger.isConnected)trigger.focus({preventScroll:true});});
 }
 const invalidAmounts=writable<boolean>(false);
 const mealChanged=writable<boolean>(false);
 const mealPlan=writable<MealPlan | undefined>(undefined);
 const offerBanner=writable<{ id: string; food: Food; } | undefined>(undefined);
 const pinsDirty=writable<boolean>(false);
 const portionFood=writable<Food | null>(null);
 const profileEditTitle=writable<string>('');
 const readyCount=writable<number>(0);
 const reviewFoods=writable<Food[]>([]);
 const reviewTotals=writable<{ kcal: number; protein: number; fat: number; carbs: number; }>({kcal:0,protein:0,fat:0,carbs:0});
 const rootNav=writable<boolean>(false);
 const selection=writable<string>('');
 const settingsSubpage=writable<boolean>(false);
 const showUpdate=writable<boolean>(false);
 const targetEditorValid=writable<boolean>(false);

 let preferences=writable<SetupPreferences>(defaultPreferences());
 let preferenceReview=writable<SetupPreferences | null>(null);
 let mealOverride=writable<string>('');
 let collapsedMeals=writable<Set<string>>(new Set<string>());
 let manualStarted=new Date();
 const adminPanel=writable<AdminPanelPort | undefined>();
 let mealSettings=writable<MealSettingsPort | undefined>(undefined);
 $: $mealPlan=$boot?.meal_plan;
 $: $selection=$mealOverride||($viewedEntry?($mealPlan?.periods.some(p=>p.id===$viewedEntry?.meal_period?.id)?$viewedEntry.meal_period?.id||'':''):
   $reviewGroups.find(group=>group.meal_suggestion)?.meal_suggestion||$activeDraft?.meal_suggestion||localMeal($mealPlan,$boot?.clock?.zone,manualStarted));
 $: $mealChanged=!!$viewedEntry&&!!$mealOverride&&$mealOverride!==$viewedEntry.meal_period?.id;
 function toggleMeal(id:string){
   const next=new Set($collapsedMeals);
   if(next.has(id))next.delete(id);
   else next.add(id);
   $collapsedMeals=next;
 }
 function revealSelectedMeal(row:HTMLElement,selected:string){
   function reveal(id:string){
     if(!id)return;
     const active=row.querySelector<HTMLButtonElement>('[aria-pressed="true"]');
     if(!active)return;
     const bounds=row.getBoundingClientRect(),button=active.getBoundingClientRect();
     if(button.left<bounds.left)row.scrollLeft+=button.left-bounds.left-3;
     else if(button.right>bounds.right)row.scrollLeft+=button.right-bounds.right+3;
   }
   const observer=new ResizeObserver(()=>reveal(selected));
   observer.observe(row);
   reveal(selected);
   return {
     update(id:string){selected=id;void tick().then(()=>reveal(id));},
     destroy(){observer.disconnect();}
   };
 }

 let profile=writable<Record<string, any>>({zone:deviceZone(),boundary_minute:240});
 let step=writable<number>(0);let preview=writable<Draft | null>(null);let setupLegal=writable<boolean>(false);let pilotIntro=writable<boolean>(false);let editProfile=writable<boolean>(false);let ageSetup=writable<boolean>(false);let profileBase=0;let reviewEdit=writable<boolean>(false);let reviewOriginal:Record<string,any>|null=null;let weightCurrent=writable<boolean>(false);let replaceWeight=writable<boolean>(false);let zoneReturn=0;let viewedEntry=writable<Entry | null>(null);let originalFood=writable<Food | null>(null);let templateMode=writable<boolean>(false);let valueEditor=writable<boolean>(false);let valueIndex=writable<number>(0);let valueBefore:Food|null=null;let reports=writable<any[]>([]);let reportStatus=writable<string>('disabled');let reportPreview=writable<{ start: string; end: string; } | null>(null);let reportListTop=0;
 let weightDialog=writable<boolean>(false);let entry=writable<Entry | null>(null);let entryDay='';let entryWeight=writable<string>('');let confirmation=writable<Draft | null>(null);
 let inputText=writable<string>('');let photos=writable<{ file: File; url: string; }[]>([]);let galleryInput=writable<HTMLInputElement | undefined>(undefined);let photoMenu=writable<boolean>(false);let cameraOpen=writable<boolean>(false);let audio:Blob|null=null;let voiceControl=writable<VoiceControlPort | undefined>(undefined);let recording=writable<boolean>(false);let transcribing=writable<boolean>(false);
 let suspendedCapture:{text:string;photos:typeof $photos;audio:Blob|null;meal:string;started:Date;depth:number}|null=null;
 let items=writable<Food[]>([]);let reviewGroups=writable<Draft[]>([]);let duplicateMeal=writable<Meal | null>(null);let reviewDate='';let correction=writable<string>('');let retrySourceId=writable<string | undefined>(undefined);let manual=writable<boolean>(false);
 let reviewRequest=0;
 let submittedSource=writable<{ id: string; text: string; correction: boolean; photos: { file: File; url: string; }[]; before: Draft[]; reported?: boolean | undefined; } | null>(null);let captureRoot:Screen="diary";let reviewOrigin:string|undefined;let captureDay=writable<string | undefined>(undefined);let reviewLoading=writable<boolean>(false);
 let ambiguousGroup:Draft|null=null;let meals=writable<Meal[]>([]);let search=writable<string>('');let mealEditor=writable<Food | null>(null);let editingMeal=writable<Meal | null>(null);let mealDay=writable<string | undefined>(undefined);let offers:{id:string;food:Food}[]=[];
 let dismissedOffers=new Set<string>();
 let recentFoods=writable<RecentFood[]>([]);let captureFoodTab=writable<"recent" | "saved">('saved');let captureSearch=writable<string>('');
 let portionDraft=writable<{ meal: RecentFood; recent?: boolean | undefined; day: string | undefined; mealId: string; scrollTop: number; } | null>(null);
 let portionAmount=writable<string>('');
 let reviewAmounts=writable<Record<string, string>>({});
 let recoveryLocal=writable<LocalFoodDraft | null>(null);let recoveryGroups=writable<Draft[]>([]);let recoveryLoaded=false;
 let storedDraftKey='';
 // Viewing or editing an existing entry or template never owns the recoverable capture.
 function ownsCaptureDraft(){return !$templateMode&&!$viewedEntry&&!$editingMeal;}
 function saveLocalFoodDraft(mode:Screen,active:Draft|null,foodItems:Food[],text:string,attachments:typeof $photos,extra:string,day:string|undefined,meal:string,started:Date,isManual:boolean,date:string,amounts:Record<string,string>,groups:Draft[],editor:boolean,editorIndex:number,editorBefore:Food|null){
   if(!recoveryLoaded||!storedDraftKey||!['capture','review'].includes(mode)||!ownsCaptureDraft())return;
   if(mode==='capture'&&!text.trim()&&!attachments.length&&!active){void clearFoodDraft(storedDraftKey);return;}
   if(mode==='review'&&!active&&!isManual)return;
   if(mode==='review'&&emptyManual(foodItems,isManual,$templateMode,$viewedEntry,active,groups,amounts,extra,date)){void clearFoodDraft(storedDraftKey);return;}
   const data:LocalFoodDraft={savedAt:Date.now(),mode:mode as 'capture'|'review',text,photos:attachments.map(p=>p.file),correction:extra,day,meal,started:started.getTime(),items:structuredClone(foodItems),manual:isManual,group:active?{id:active.id,version:active.version}:undefined,reviewDate:date,editor,editorIndex,editorBefore:structuredClone(editorBefore),amounts:structuredClone(amounts),groupVersions:Object.fromEntries(groups.map(g=>[g.id,g.version]))};
   void writeFoodDraft(storedDraftKey,data);
 }
 function forgetLocalFoodDraft(){$recoveryLocal=null;$recoveryGroups=[];return clearFoodDraft(storedDraftKey);}
 $: if(recoveryLoaded&&$boot?.profile)saveLocalFoodDraft($screen,$activeDraft,$items,$inputText,$photos,$correction,$captureDay,$mealOverride,manualStarted,$manual,reviewDate,$reviewAmounts,$reviewGroups,$valueEditor,$valueIndex,valueBefore);
 const recoverableFood=(drafts:Draft[])=>drafts.filter(d=>d.kind==='food'&&d.state==='open'&&!d.template);
 function compatibleLocalFood(local:LocalFoodDraft,groups:Draft[]){
   const versions={...local.groupVersions,...(local.group?{[local.group.id]:local.group.version}:{})};
   return Object.keys(versions).length===groups.length&&groups.every(g=>versions[g.id]===g.version);
 }
 async function discardStaleLocalFood(){
   $recoveryLocal=null;await clearFoodDraft(storedDraftKey);
   notify('Черновик изменился. Устаревшие локальные изменения не восстановлены.',true);
 }
 async function loadFoodRecovery(b:Bootstrap,recovered:{committed:boolean;action?:string}|null){
   recoveryLoaded=false;
   storedDraftKey=draftStorageKey();
   await pruneFoodDrafts(storedDraftKey);
   $recoveryLocal=await readFoodDraft(storedDraftKey);
   const drafts=await api<Draft[]>('drafts');
   for(const draft of drafts.filter(d=>d.kind==='food'&&d.state==='open'&&d.template))await api('draft_cancel',{id:draft.id,version:draft.version});
   $recoveryGroups=recoverableFood(drafts);
   // confirm_food saves an edit to a confirmed entry, independent of this capture.
   if(recovered?.committed&&['food_review_save','abandon_food'].includes(recovered.action||'')&&!$recoveryGroups.length)$recoveryLocal=null;
   // Never apply local edits or metadata to a newer or already closed server draft.
   if($recoveryLocal&&!compatibleLocalFood($recoveryLocal,$recoveryGroups))await discardStaleLocalFood();
   if($recoveryLocal?.mode==='review'&&!$recoveryLocal.group&&!$recoveryLocal.manual)$recoveryLocal=null;
   if(!$recoveryLocal&&!$recoveryGroups.length)await clearFoodDraft(storedDraftKey);
   recoveryLoaded=true;
 }
 async function discardRecovery(){await api('abandon_food',{groups:$recoveryGroups.map(d=>({id:d.id,version:d.version}))});await forgetLocalFoodDraft();}
 async function resumeFoodRecovery(){
   const epoch=sessionVersion();recoveryLoaded=false;let local=$recoveryLocal;let savedGroups=$recoveryGroups;
   try{
   savedGroups=$recoveryGroups=recoverableFood(await api<Draft[]>('drafts'));
   if(local&&!compatibleLocalFood(local,savedGroups)){local=null;await discardStaleLocalFood();}
   const group=savedGroups.find(g=>g.id===local?.group?.id)||savedGroups[0];
   if(!group&&!local){await refresh();return;}
   $reviewAmounts={};captureRoot='diary';$templateMode=false;$viewedEntry=null;$editingMeal=null;$valueEditor=false;resetCapture();
   $captureDay=local?.day||group?.origin_day||group?.day||$currentDay?.id;$mealDay=$captureDay;
   if($captureDay&&$captureDay!==$currentDay?.id)await selectDay($captureDay);
   if(group){
     navigate('diary',true);await showDraft(group);
     if(local&&!compatibleLocalFood(local,$reviewGroups)){local=null;await discardStaleLocalFood();$captureDay=get(activeDraft)?.origin_day||get(activeDraft)?.day||$currentDay?.id;$mealDay=$captureDay;}
     if(local&&local.group&&local.group.id===get(activeDraft)?.id&&local.group.version===get(activeDraft)?.version&&!get(activeDraft)?.processing){$items=local.items;reviewDate=local.reviewDate;$correction=local.correction;$valueEditor=!!local.editor;$valueIndex=local.editorIndex??0;valueBefore=local.editorBefore??null;}
   }else if(local?.mode==='review'&&local.manual){
     $items=local.items;$manual=true;$valueEditor=!!local.editor||!validItems($items);$valueIndex=local.editorIndex??0;valueBefore=local.editorBefore??null;reviewOrigin=$captureDay;reviewDate=local.reviewDate;$correction=local.correction;navigate('review');
   }else if(local){
     [$meals,$recentFoods]=await Promise.all([api<Meal[]>('meals'),api<RecentFood[]>('recent_foods')]);$captureFoodTab='saved';$captureSearch='';navigate('capture');
     $inputText=local.text;$photos=local.photos.map(file=>({file,url:URL.createObjectURL(file)}));
   }
   if(local?.amounts)$reviewAmounts=Object.fromEntries(Object.entries(local.amounts).filter(([k])=>k.startsWith('local:')&&!group||$recoveryGroups.some(g=>k.startsWith(g.id+':')&&local?.groupVersions?.[g.id]===g.version)||$reviewGroups.some(g=>k.startsWith(g.id+':')&&local?.groupVersions?.[g.id]===g.version)));
   $mealOverride=local?.meal||'';manualStarted=local?new Date(local.started):new Date();$recoveryLocal=null;$recoveryGroups=[];}catch(e){if(epoch===sessionVersion()){++reviewRequest;clearTimeout(pollTimer);resetCapture();activeDraft.set(null);$reviewGroups=[];$recoveryLocal=local;$recoveryGroups=savedGroups;navigate('diary',true);}throw e;}finally{if(epoch===sessionVersion())recoveryLoaded=true;}
 }
 $: $reviewFoods=$reviewGroups.length?$reviewGroups.flatMap(g=>(g.id===$activeDraft?.id?$items:editableItems(g)).map((f,i)=>displayReviewFood(f,g,i,$reviewAmounts))):$items.map((f,i)=>displayReviewFood(f,null,i,$reviewAmounts));
 $: $invalidAmounts=Object.keys($reviewAmounts).length>0&&!validItems($reviewFoods);
 $: $reviewTotals=validItems($reviewFoods)?$reviewFoods.reduce((sum,f)=>{const v=total(f);for(const [k] of metrics)sum[k]+=v[k];return sum;},{kcal:0,protein:0,fat:0,carbs:0}):{kcal:0,protein:0,fat:0,carbs:0};
 $: $portionFood=$portionDraft?withPortion($portionDraft.meal.food,$portionAmount):null;
 let initializing=writable<boolean>(true);let initializationError=writable<string>('');
 let recentHistory=writable<HistoryPoint[]>([]);let historyLoading=writable(false);let historyFailed=writable(false);let energy=writable<any>(null);let pins=writable<Record<string, string>>({});let report=writable<any>(null);
 const historyOffsets=writable({weight:0,kcal:0});
 let targetEditor=writable<{ key: string; automatic: boolean; value: string; } | null>(null);
 let profileFromTarget=false;let profileEditSteps:number[]=[];let profileTop=0;let settingsTop=0;let mealSettingsTitle=writable<string>('Приёмы пищи');let mealSettingsDirty=writable<boolean>(false);let boundaryRevision=writable<number>(0);
 $: $profileEditTitle=$screen==='profile'&&$editProfile&&!$ageSetup&&$step>=0?($step===8?'Проверка изменений':profileRows($profile).find(row=>row.step===$step)?.label||'Профиль'):'';
 $: $pinsDirty=!!$energy&&metrics.some(([key])=>($pins[key]||'')!==($energy.pins[key]?.toString()||''));
 $: $targetEditorValid=!!$targetEditor&&($targetEditor.automatic||(/^\d+$/.test($targetEditor.value.trim())&&Number.isSafeInteger(Number($targetEditor.value))&&Number($targetEditor.value)>=($targetEditor.key==='kcal'?1:0)));
 let weightEnabled=writable<boolean>(false);let weightGap=writable<boolean>(true);let settingsPage=writable<string>('');let zone=writable<string>($profile.zone);let boundary=writable<string>('04:00');let weightTime=writable<string>('08:00');let reportTime=writable<string>('20:00');let reportPeriod=writable<number>(7);let reportWeekday=writable<number>(6);let weightDays=writable<number[]>([0,1,2,3,4,5,6]);
 const feedbackDiagnostics=writable<FeedbackDiagnostics|null>(null),includeFeedbackDiagnostics=writable(true);
 let feedback=writable<boolean>(false);let feedbackText=writable<string>('');let feedbackImages=writable<{ file: File; url: string; }[]>([]);let feedbackError=writable<string>('');let feedbackBusy=writable<boolean>(false);let feedbackPosition=writable<{ x: number; y: number; } | null>(null);
 let surveyAnswers=writable<Record<string, any>>({_version:2,_section:0,_android:false,details:{}});let surveyOffer=writable<boolean>(false);
 let surveyRevision=0,surveySaved='',surveyRetry:string|null=null,surveyDirty=false,surveySaveError=writable<string>('');
 let surveySaveTask=writable<Promise<void> | null>(null),surveySaveTimer:number|undefined;let completeness=writable<Day | undefined>(undefined);
 function syncSurvey(b:Bootstrap|null){
   if(b?.survey?.offer){
     if(!$surveyOffer){
       $surveyAnswers={...b.survey.draft};
       const platform=telegram?.platform?.toLowerCase()||'';
       $surveyAnswers._android=!!$surveyAnswers._android||platform.startsWith('android')||/Android/i.test(navigator.userAgent);
       surveyRevision=b.survey.revision;surveySaved=JSON.stringify($surveyAnswers);$surveyOffer=true;
     }
   }else if(b){$surveyOffer=false;}
 }
 $: syncSurvey($boot);
 $: $completeness=$boot?.completeness;
 let confirmAction=writable<{ title: string; description: string; destructive?: boolean | undefined; label?: string | undefined; run: () => Promise<void>; } | null>(null);let destinationLoading=writable<string>('');let retryProposal=writable<string | null>(null);let toast=writable<string>('');let toastError=writable<boolean>(false);let accountDeleted=writable<boolean>(false);let toastTimer:number|undefined;
 let backdropPressed=writable<boolean>(false);let expenditureHelp=writable<boolean>(false);let capturePanel=writable<HTMLDivElement | undefined>(undefined);let dayGesture:{id:number;x:number;y:number;horizontal:boolean;back:boolean;diary:boolean;node?:HTMLElement;preview?:HTMLElement;previewKey?:string;offset?:number;distance?:number;frame?:number;lastX:number;lastTime:number;velocity:number;width:number}|null=null;let suppressGestureClick=false;let dayAnimation:Animation|undefined;let visibleBottom=writable<number>(window.innerHeight);let keyboardInset=writable<number>(0);let lastDayCheck=0;
 let pollTimer:number|undefined;
 $: captureOrigin=$stack[$stack.length-1]||'diary';
 $: $rootNav=['diary','stats','capture'].includes($screen)&&!($screen==='capture'&&$templateMode);
 $: $displayScreen=$screen==='capture'&&!$templateMode?captureOrigin:$screen;
 $: $showUpdate=!!($boot?.show_update&&$screen==='diary'&&!$initializing&&!$initializationError&&!$destinationLoading);
 $: $hasDialog=!!(dateChoice||$recognitionInterrupted||$feedback||$confirmation||$confirmAction||$duplicateMeal||$weightDialog||$entry||$photoMenu||$cameraOpen||$showUpdate||$targetEditor);
 $: $offerBanner=$screen==='diary'&&$currentDay?.id===$currentDay?.today&&!$hasDialog&&!$destinationLoading&&!$toast?offers.find(offer=>!dismissedOffers.has(offer.id)):undefined;
 $: $settingsSubpage=$screen==='settings'&&!!$settingsPage;
 $: if($stack.length||$screen==='report'&&$report||$screen==='review'||$screen==='capture'||$settingsSubpage||$hasDialog)telegram?.BackButton.show();else telegram?.BackButton.hide();
 $: suspendedCaptureDirty=!!(suspendedCapture?.text||suspendedCapture?.photos.length||suspendedCapture?.audio);
 $: if($inputText||$photos.length||audio||suspendedCaptureDirty||$recording||$transcribing||$feedbackText||$feedbackImages.length||surveyDirty||($screen==='review'&&!emptyManual($items,$manual,$templateMode,$viewedEntry,$activeDraft,$reviewGroups,$reviewAmounts,$correction,reviewDate)&&(Object.keys($reviewAmounts).length||(!$viewedEntry&&!$editingMeal)||entryChanged($items,$originalFood)||$correction||reviewDate))||($screen==='capture'&&$activeDraft?.processing)||($screen==='settings'&&$settingsPage==='meals'&&$mealSettingsDirty)||($screen==='target'&&($pinsDirty||$targetEditor))||($screen==='profile'&&$editProfile&&!$ageSetup&&$step>=0&&JSON.stringify($profile)!==JSON.stringify($boot?.profile)))telegram?.enableClosingConfirmation?.();else telegram?.disableClosingConfirmation?.();
 $: steps=questionnaireSteps($profile,!$boot?.profile);
 $: if($failure)notify($failure,true);
 let seenSession=0;
 $: if($sessionEpoch!==seenSession){seenSession=$sessionEpoch;appearanceHost.invalidate();resetSession();}
 function resetSession(){
   dismissDatePicker();
   ++reviewRequest;clearTimeout(pollTimer);clearTimeout(toastTimer);recoveryLoaded=false;void forgetLocalFoodDraft();resetCapture();
   suspendedCapture?.photos.forEach(photo=>URL.revokeObjectURL(photo.url));suspendedCapture=null;
   $profile={zone:deviceZone(),boundary_minute:240};
   $preferences=defaultPreferences();$preferenceReview=null;profileBase=0;$step=0;$preview=null;$setupLegal=false;$pilotIntro=false;$editProfile=false;$ageSetup=false;$reviewEdit=false;reviewOriginal=null;$weightCurrent=false;$replaceWeight=false;
   $items=[];$reviewGroups=[];reviewDate='';$reviewLoading=false;$viewedEntry=null;$originalFood=null;$templateMode=false;$valueEditor=false;
   $weightDialog=false;$entry=null;$entryWeight='';entryDay='';$confirmation=null;$confirmAction=null;
   $meals=[];$recentFoods=[];$captureFoodTab='saved';$mealEditor=null;$editingMeal=null;$duplicateMeal=null;offers=[];dismissedOffers=new Set();$search='';
   $portionDraft=null;$portionAmount='';
   $recentHistory=[];$historyFailed=false;$energy=null;$pins={};$targetEditor=null;profileFromTarget=false;profileEditSteps=[];$reports=[];$report=null;$reportStatus='disabled';$destinationLoading='';$retryProposal=null;$toast='';$completeness=undefined;
   $feedback=false;$feedbackText='';clearFeedbackImages();$feedbackError='';$feedbackDiagnostics=null;$includeFeedbackDiagnostics=true;
   $surveyAnswers={_version:2,_section:0,_android:false,details:{}};$surveyOffer=false;clearTimeout(surveySaveTimer);surveyRevision=0;surveySaved='';surveyRetry=null;surveyDirty=false;$surveySaveError='';$surveySaveTask=null;
   $captureDay=undefined;reviewOrigin=undefined;$mealDay=undefined;$settingsPage='';
 }
 function editableItems(d:Draft):Food[]{
   const values=d.manual_input?[d.manual_input]:d.items||[];
   return values.map(x=>canonicalBasis({...x,amount:x.amount??NaN,basis_amount:x.basis_amount??NaN,basis:Object.fromEntries(metrics.map(([key])=>[key,x.basis[key]??NaN])) as Food['basis']}));
 }
 function sameItems(d:Draft){return JSON.stringify($items)===JSON.stringify(editableItems(d));}
 function groupName(d:Draft){return d.manual_input?.name||d.items?.map(i=>i.name).join(', ')||d.pending?.name as string||d.candidate_hint||'Неопознанное блюдо';}
 function applyDraft(d:Draft){activeDraft.set(d);$items=editableItems(d);reviewDate='';$manual=false;}

 function notify(text:string,isError=false){$toastError=isError;$toast=text;clearTimeout(toastTimer);toastTimer=window.setTimeout(()=>$toast='',6500);}
 function dismissOffer(id:string){dismissedOffers=new Set([...dismissedOffers,id]);}
 async function answerOffer(id:string,accept:boolean){await api('offer_answer',{id,accept});offers=offers.filter(offer=>offer.id!==id);offers=await api('offers');if(accept)notify('Блюдо сохранено');}
 async function dismissUpdate(){await api('update_seen');boot.update(b=>b?{...b,show_update:false,show_meal_update:false}:b);}
 function error(e:unknown){failure.set(e instanceof Error?e.message:'Не удалось выполнить действие.');}
 async function showDraft(draft:Draft,snapshot?:Draft[]){
   const request=++reviewRequest;clearTimeout(pollTimer);
   if(get(screen)!=='review'){$reviewGroups=[draft];reviewOrigin=draft.origin_day||(get(screen)==='capture'?$captureDay:get(currentDay)?.id);}
   applyDraft(draft);$reviewLoading=true;
   if(get(screen)!=='review')navigate('review');
   try{
     const ds=snapshot??await api<Draft[]>('drafts');
     if(request!==reviewRequest||get(screen)!=='review')return;
     $reviewGroups=ds.filter(d=>d.kind===draft.kind&&(draft.kind!=='edit'||d.id===draft.id));
     const current=$reviewGroups.find(d=>d.id===draft.id);
     if(!current){if($reviewGroups[0])applyDraft($reviewGroups[0]);else {await finishReview(reviewOrigin,false);return;}}
     else applyDraft(current);
     if(get(activeDraft)?.processing)poll();else if(get(activeDraft))finishRecognition(get(activeDraft)!);
   }catch(e){
     // An accepted recognition is still running if the first status read fails.
     if(!(e instanceof UncertainOperationError)||!get(activeDraft)?.processing)throw e;
     if(request!==reviewRequest||get(screen)!=='review')return;
     poll();
   }finally{if(request===reviewRequest)$reviewLoading=false;}
 }
 async function syncClock(b:Bootstrap){
   const detected=deviceZone();
   if(b.profile&&b.diary&&validZone(detected)&&detected!==b.profile.zone){
     await api('settings',{clock:[detected,b.profile.boundary_minute??240]});
     return refresh(undefined,true);
   }
   return b;
 }
 async function checkDiaryClock(){
   if(get(recognitionInterrupted))return;
   const b=get(boot),d=get(currentDay);
   if(get(busy)||get(screen)!=='diary'||!b?.profile||!d||!b.clock)return;
   const zoneChanged=validZone(deviceZone())&&deviceZone()!==b.profile.zone;
   const boundaryPassed=Date.now()>=Date.parse(b.clock.next_boundary);
   const surveyDue=!!b.survey_due&&!b.survey&&Date.now()>=Date.parse(b.survey_due);
   if(!zoneChanged&&!boundaryPassed&&!surveyDue)return;
   await perform(async()=>{
     if(zoneChanged)await api('settings',{clock:[deviceZone(),b.profile!.boundary_minute??240]});
     const updated=await refresh(d.id===d.today?undefined:d.id,true);
     profileBase=updated.profile_version;
     offers=await api('offers');
   });
 }
 async function init(){if(get(busy))return;$accountDeleted=false;$initializing=true;$initializationError='';try{await perform(async()=>{
 let b=await refresh(undefined,true);
 if(b.pilot&&b.access!=='blocked')void api('pilot_open').catch(()=>{});
 if(useAssignedAppearance()){
   startingAppearance=true;
   try{const result=await appearanceHost.switchTo(b.design);if(result!=='switched'&&result!=='unchanged')throw new Error('Не удалось загрузить оформление. Повторите попытку.');}
   finally{startingAppearance=false;}
 }
 const recovered=b.access==='blocked'?null:await recoverOperation();
 if(recovered!==null){b=await refresh();notify(recovered.committed?'Предыдущая операция сохранена. Проверьте результат.':'Предыдущая операция не была сохранена. Можно продолжить.');}
 profileBase=b.profile_version;
 // Even when diary recovery is unavailable, scope local data to the
 // authenticated generation so account deletion can remove it.
 if(privacyOnly(b.access)||b.profile_review_required||!b.profile){storedDraftKey=draftStorageKey();await pruneFoodDrafts(storedDraftKey);}
 if(privacyOnly(b.access)){navigate('privacy',true);return;}
 if(b.profile)b=await syncClock(b);
 profileBase=b.profile_version;
 const saved=b.drafts?.find(d=>d.kind==='mini_profile');
 if(b.profile_review_required){
   $profile=cleanProfile(b.questionnaire?.scope_version===b.scope_version&&b.questionnaire.review?b.questionnaire.profile:b.profile!);
   $ageSetup=true;$editProfile=true;$setupLegal=false;
   if(b.questionnaire?.scope_version===b.scope_version&&b.questionnaire.review){
     $step=resumeQuestionnaireStep(b.questionnaire.step,$profile);navigate('onboarding',true);
     if($step===8){$preview=saved||await api('profile_preview',{profile:$profile,base:profileBase});}
   }else{navigate('welcome',true);$pilotIntro=false;}
 }else if(b.profile){
   await loadFoodRecovery(b,recovered);
   navigate('diary',true);offers=b.diary?await api('offers'):[];
   if(b.questionnaire?.review&&b.age_review){$profile=cleanProfile(b.questionnaire.profile);$ageSetup=true;$editProfile=true;$step=resumeQuestionnaireStep(b.questionnaire.step,$profile,!b.profile);$setupLegal=true;navigate('profile');if($step===8){$preview=saved||await api('profile_preview',{profile:$profile,base:profileBase});}return;}
   const start=telegram?.initDataUnsafe?.start_param||new URLSearchParams(location.search).get('destination');
   // The account and diary are ready. A deep-link failure belongs to the
   // destination screen, not to the fatal startup/retry screen.
   if(start?.startsWith('report_')||start?.startsWith('proposal_'))$initializing=false;
   if(start?.startsWith('report_'))await openReport(start.slice(7));
   if(start?.startsWith('proposal_'))await openProposal(start.slice(9));
   if(start==='weight'&&b.can_weigh&&b.diary?.id===b.diary?.today&&b.diary&&!b.diary.entries.some(e=>e.kind==='weight')){
     const epoch=sessionVersion();
     if(await api<boolean>('weight_prompt_claim',{day:b.diary.id})){
       checkSession(epoch);entryDay='';$entryWeight='';$weightDialog=true;
     }
   }
   if(start==='survey'&&b.survey?.offer)navigate('survey');
   if(start==='food')setTimeout(()=>void openCapture(),0);
 }else{
   if(b.questionnaire?.profile){
     $profile={...$profile,...cleanProfile(b.questionnaire.profile)};
     const defaults=defaultPreferences(),savedPreferences=b.questionnaire.preferences;
     $preferences={...defaults,...savedPreferences,weight:{...defaults.weight,...savedPreferences?.weight}};
     $step=resumeQuestionnaireStep(b.questionnaire.step,$profile,!b.profile);navigate('onboarding',true);
     if($step===8){if(saved)$preview=saved;else await makePreview();}
   }
   else navigate('welcome',true);$pilotIntro=b.pilot;
 }
 });if($initializing){$initializationError=get(failure);if($initializationError){$toast='';clearTimeout(toastTimer);}}}finally{$initializing=false;}}
 function editField(field:number){profileTop=window.scrollY;profileEditSteps=[];$profile=cleanProfile($boot!.profile!);profileBase=$boot!.profile_version;$ageSetup=false;$editProfile=true;$setupLegal=true;$preview=null;$step=field;if(field>=0)window.scrollTo(0,0);}
 function openProfile(){profileFromTarget=false;editField(-1);navigate('profile');}
 function openGoalField(field:number){
   const open=()=>{profileFromTarget=true;navigate('profile');editField(field);};
   if($pinsDirty)askSettingsConfirm('Выйти без сохранения?','Изменения целей питания не сохранятся.','Выйти',()=>{loadPins();open();});
   else open();
 }
 function askSettingsConfirm(title:string,description:string,label:string,run:()=>void|Promise<void>){$confirmAction={title,description,label,destructive:label==='Удалить'||label==='Выйти',run:async()=>{await run();}};}
 function closeProfileEditor(){
   $preview=null;$profile=cleanProfile($boot!.profile!);$step=-1;
   if(profileFromTarget){profileFromTarget=false;back();}
   else requestAnimationFrame(()=>window.scrollTo(0,profileTop));
 }
 async function ageReview(){$profile=cleanProfile($boot!.profile!);profileBase=$boot!.profile_version;$editProfile=true;$ageSetup=true;$setupLegal=true;navigate('profile');if(!$profile.sex||!$profile.height||!$profile.weight||!$profile.everyday_routine){$step=0;}else await makePreview();}
 function onBack(){if(dateChoice){dismissDatePicker();return;}publicTransition?.skipTransition();if(!gestureCommitting){if(dayGesture)cancelGesture();if(gestureSettling)dayAnimation?.cancel();}if($feedback){if(!$feedbackBusy)$feedback=false;return;}if($recognitionWaiting){stopRecognitionWaiting();return;}if($recognitionInterrupted||$busy||$feedbackBusy)return;if($showUpdate){void perform(dismissUpdate);return;}if($cameraOpen){$cameraOpen=false;return;}if($photoMenu){$photoMenu=false;return;}$retryProposal=null;if($recording){$voiceControl?.cancel();return;}if($transcribing){$voiceControl?.cancel();return;}if($targetEditor){$targetEditor=null;return;}if($confirmation){const draft=$confirmation;if(draft.kind==='target'&&!draft.proposal)void perform(async()=>{await api('draft_cancel',{id:draft.id,version:draft.version});$confirmation=null;});else $confirmation=null;return;}if($confirmAction){$confirmAction=null;return;}if($duplicateMeal){$duplicateMeal=null;return;}if($weightDialog){if(!requestSheetDismiss('weight'))$weightDialog=false;return;}if($entry){if(!requestSheetDismiss('weight'))$entry=null;return;}if($screen==='portion'){void returnFromPortion();return;}if($screen==='survey'){if($surveySaveError===SURVEY_CONFLICT){window.location.reload();return;}void perform(async()=>{await flushSurvey();back();});return;}if($screen==='settings'){if($settingsPage)leaveSettingsPage();else{const top=back();if(get(screen)==='stats')void perform(()=>openStats(top));}return;}if($screen==='target'){leaveTarget();return;}if($screen==='report'&&$report){$report=null;requestAnimationFrame(()=>window.scrollTo(0,reportListTop));return;}if($screen==='review'&&($activeDraft||$manual||$viewedEntry||$templateMode)){
   if(document.activeElement instanceof HTMLElement&&document.activeElement.matches('input,textarea'))document.activeElement.blur();
   if(emptyManual($items,$manual,$templateMode,$viewedEntry,$activeDraft,$reviewGroups,$reviewAmounts,$correction,reviewDate)){void perform(leaveReview);return;}
	   if($valueEditor){if(valueBefore){const previous=valueBefore;if(entryChanged([$items[$valueIndex]],previous)){$confirmAction={title:'Вернуться без сохранения изменений?',destructive:true,description:'Изменения значений будут потеряны.',run:async()=>{replaceItem($valueIndex,previous);$valueEditor=false;valueBefore=null;}};return;}replaceItem($valueIndex,previous);$valueEditor=false;valueBefore=null;return;}if(!validItems($items)){askCancel();return;}}
   if(Object.keys($reviewAmounts).length||(!$viewedEntry&&!$editingMeal)||entryChanged($items,$originalFood)||$editingMeal&&($items.length!==1||$reviewGroups.length>1)||$correction||$photos.length||audio){
     $confirmAction={title:'Вернуться без сохранения изменений?',destructive:true,description:'Несохранённые изменения будут потеряны.',run:async()=>{await leaveReview();}};return;
   }
   void perform(leaveReview);return;
 }if($screen==='capture'&&$templateMode&&!$inputText&&!$photos.length&&!audio&&!$activeDraft){void perform(leaveReview);return;}if($screen==='capture'&&($inputText||$photos.length||audio||$activeDraft?.processing||$templateMode)){$confirmAction={title:'Отменить запись?',destructive:true,description:'Введённые данные не сохранятся.',run:async()=>{await leaveReview();}};return;}if($screen==='capture'&&requestSheetDismiss('capture'))return;if(($screen==='onboarding'||$screen==='profile')&&$step>=0){previousStep();return;}back();if(get(screen)==='review'&&get(activeDraft)?.processing)poll();}
 let startupReleaseCheck=true;
 const releaseUpdater=createReleaseUpdater(import.meta.env.VITE_NUTRIUM_RELEASE||'local',()=>{
   if(telegram?.isActive===false)return false;
   if(startupReleaseCheck)return true;
   // Reload only from a resting root screen, never a form, sheet, gesture,
   // recognition request, or an unfinished/unsent draft.
   return !$initializing&&!$busy&&!$connectionWaiting&&!$recognitionWaiting&&!$recognitionInterrupted&&!$hasDialog
     &&!$stack.length&&['diary','stats','welcome'].includes($screen)
     &&!$feedbackBusy&&!$feedbackText&&!$feedbackImages.length&&!$inputText&&!$photos.length&&!audio&&!suspendedCapture
     &&!$recording&&!$transcribing&&!$activeDraft&&!$reviewLoading&&!$mealSettingsDirty&&!surveyDirty&&!$surveySaveTask
     &&!publicAppearanceSwitch&&!gestureSettling&&!dayGesture
     &&!document.activeElement?.matches('input,textarea,select,[contenteditable]');
 },notify);
 onMount(()=>{try{const p=JSON.parse(localStorage.getItem('nutrium.feedbackPosition')||'null');if(p&&Number.isFinite(p.x)&&Number.isFinite(p.y))$feedbackPosition={x:p.x,y:p.y};}catch{}telegram?.ready();telegram?.expand();const syncChrome=()=>syncNativeChrome($initializing||$initializationError?startupChrome:rendererDefinition.chrome);syncChrome();telegram?.onEvent?.("themeChanged",syncChrome);telegram?.onEvent?.("fullscreenChanged",syncChrome);try{if(telegram?.isVersionAtLeast?.("7.7"))telegram.disableVerticalSwipes?.();}catch{}try{if(telegram?.isVersionAtLeast?.("8.0")&&!telegram.isFullscreen){telegram.requestFullscreen?.();}}catch{/* Expanded layout is the fallback. */}const fullscreenFailed=()=>{telegram?.expand();};telegram?.onEvent?.('fullscreenFailed',fullscreenFailed);
 telegram?.BackButton.onClick(onBack);const disposeViewport=observeViewport(value=>{$visibleBottom=value.visibleBottom;$keyboardInset=value.keyboardInset;});void (async()=>{
   if(import.meta.env.DEV||import.meta.env.MODE==='test'){
     const requested=new URLSearchParams(location.search).get('renderer');
     if(requested&&(designIds.includes(requested as DesignId)||import.meta.env.MODE==='test'&&requested==='proof'))await appearanceHost.switchTo(requested as RendererId);
   }
   const reloading=await releaseUpdater.check();startupReleaseCheck=false;
   if(!reloading)await init();
 })();const ticker=window.setInterval(()=>{if(document.visibilityState==='visible'&&performance.now()-lastDayCheck>=15000){lastDayCheck=performance.now();void checkDiaryClock();}releaseUpdater.apply();},5000);
 const activated=()=>{void checkDiaryClock();void releaseUpdater.check();};
 const visibility=()=>{if(document.visibilityState!=='visible'&&$recording)stopRecording();if(document.visibilityState==='visible')activated();};
 document.addEventListener('visibilitychange',visibility);window.addEventListener('pageshow',activated);window.addEventListener('online',activated);telegram?.onEvent?.('activated',activated);
 return()=>{telegram?.BackButton.offClick(onBack);telegram?.offEvent?.('fullscreenFailed',fullscreenFailed);telegram?.offEvent?.('themeChanged',syncChrome);telegram?.offEvent?.('fullscreenChanged',syncChrome);telegram?.offEvent?.('activated',activated);clearInterval(ticker);releaseUpdater.destroy();clearTimeout(pollTimer);if($recording)stopRecording();document.removeEventListener('visibilitychange',visibility);window.removeEventListener('pageshow',activated);window.removeEventListener('online',activated);disposeViewport();};});
 async function makePreview(removePins=false){
   $preview=await api<Draft>('profile_preview',{profile:$profile,base:profileBase,remove_pins:removePins});
   $step=8;$reviewEdit=false;reviewOriginal=null;$weightCurrent=false;$replaceWeight=false;
 }
 function editReviewAnswer(field:number){
   if($busy||!$preview)return;
   reviewOriginal={...$profile};$reviewEdit=true;$step=field;$expenditureHelp=false;
 }
 async function saveStep(){
   const years=age($profile.birth,$profile.zone);
   if($step===1&&$boot?.profile&&!$boot.profile_review_required&&years!==null&&years>=0&&years<14){
     askSettingsConfirm('Сохранить дату рождения?','Nutrium доступен с 14 лет. Дневник будет недоступен до достижения этого возраста. Ваши записи сохранятся; данные можно скачать или удалить.','Сохранить',async()=>{
       await api('profile_birth_correct',{birth:$profile.birth,base:profileBase,confirm:true});
       const b=await refresh();profileBase=b.profile_version;$profile=cleanProfile(b.profile!);$ageSetup=true;$editProfile=true;$setupLegal=false;$preview=null;$reviewEdit=false;reviewOriginal=null;$pilotIntro=false;navigate('welcome',true);
     });return;
   }
   $profile=validateStep($profile,$step,!$boot?.profile);
   if($preferenceReview){
     await api('questionnaire',{profile:$profile,step:8,base:profileBase,preferences:$preferences});
     $preferenceReview=null;await makePreview();return;
   }
   if($step===12){$step=zoneReturn;return;}
   if($reviewEdit){
     if($step===3&&$profile.training!=='none'&&!$profile.training_duration){$step=4;return;}
     const years=age($profile.birth,$profile.zone);
     if(years!==null&&years>=14){
       if(!$profile.sex||!$profile.height||!$profile.weight){$step=2;return;}
       if(!$profile.training){$step=3;return;}
       if($profile.training!=='none'&&!$profile.training_duration){$step=4;return;}
       if(!$profile.everyday_routine){$step=6;return;}
     }
     await api('questionnaire',{profile:$profile,step:8,base:profileBase,preferences:$preferences});
     await makePreview();return;
   }
   if($editProfile&&!$ageSetup){
     if($boot?.profile_review_required){
       if(!$profile.sex||!$profile.height||!$profile.weight){advanceProfileEdit(2);return;}
       if(!$profile.training){advanceProfileEdit(3);return;}
       if($profile.training!=='none'&&!$profile.training_duration){advanceProfileEdit(4);return;}
       if(!$profile.everyday_routine){advanceProfileEdit(6);return;}
     }
     if($step===3&&$profile.training!=='none'&&!$profile.training_duration){advanceProfileEdit(4);return;}
     if(($step===3||$step===4)&&!$profile.everyday_routine){advanceProfileEdit(6);return;}
     if($step===6&&!$profile.training){advanceProfileEdit(3);return;}
     const previous=$step;
     await makePreview();
     profileEditSteps=[...profileEditSteps,previous];
     const proposed=$preview?.preview?.target;
     const current=$boot?.diary?.target;
     if((!proposed&&!current) || $preview?.preview?.unchanged || (current&&proposed&&metrics.every(([key])=>proposed[key]===current[key]))){
       await finishProfile(false);
     }
     return;
   }
   const sequence=questionnaireSteps($profile,!$boot?.profile);
   const next=sequence[sequence.indexOf($step)+1]??8;
   if(!validZone($profile.zone)){zoneReturn=$step;$step=12;return;}
   await api('questionnaire',{profile:$profile,step:next,base:profileBase,preferences:$preferences});
   if(next===8)await makePreview();else $step=next;
 }
 function advanceProfileEdit(next:number){profileEditSteps=[...profileEditSteps,$step];$step=next;window.scrollTo(0,0);}
 function previousStep(){
   if($preferenceReview){$preferences=$preferenceReview;$preferenceReview=null;$step=8;return;}
   if($reviewEdit){$profile=reviewOriginal||$profile;$reviewEdit=false;reviewOriginal=null;$step=8;return;}
   if($editProfile&&!$ageSetup){
     if(profileEditSteps.length){$preview=null;$step=profileEditSteps.at(-1)!;profileEditSteps=profileEditSteps.slice(0,-1);window.scrollTo(0,0);return;}
     if(JSON.stringify($profile)!==JSON.stringify(cleanProfile($boot!.profile!)))askSettingsConfirm('Выйти без сохранения?','Изменения не будут сохранены.','Выйти',closeProfileEditor);
     else closeProfileEditor();
     return;
   }
   if($step===12){$step=zoneReturn;return;}
   const i=steps.indexOf($step);if(i<=0){back();return;}$step=steps[i-1];$preview=null;
 }
 async function finishProfile(useTarget:boolean){
   if(!$preview)return;const existing=!!$boot?.profile;const reviewRequired=!!$boot?.profile_review_required;
   await api('profile_confirm',{id:$preview.id,version:$preview.version,use_target:useTarget,...(!existing||reviewRequired?{scope_version:$boot?.scope_version}:{}),...(!existing?{preferences:$preferences}:{}),legal_version:$setupLegal?$boot?.legal_version:'',weight_current:$weightCurrent,replace_weight:$replaceWeight,confirm_remove_pins:!!Object.keys($preview.preview?.removed_pins||{}).length});
   const b=await refresh();if(!existing||reviewRequired)await loadFoodRecovery(b,null);profileBase=b.profile_version;$profile={...b.profile};
   $preview=null;$ageSetup=false;$editProfile=false;
   if(existing&&$screen==='profile'){
     $step=-1;
     if(profileFromTarget){profileFromTarget=false;if(b.personal_available){back();$energy=await api('energy');loadPins();}else{back();back();}}
     else requestAnimationFrame(()=>window.scrollTo(0,profileTop));
   }else navigate('diary',true);
   if(existing)notify(!b.diary?.target&&b.personal_available?'Профиль сохранён. Рассчитайте цели питания заново.':'Настройки сохранены');
 }
 function releaseSource(){if($submittedSource){$submittedSource.photos.forEach(p=>{if(!$photos.includes(p))URL.revokeObjectURL(p.url);});$submittedSource=null;}}
 function resetCapture(preserveSubmitted=false){if(!preserveSubmitted)$reviewAmounts={};if(!preserveSubmitted){$mealOverride='';}$voiceControl?.cancel();$recording=$transcribing=false;$inputText='';if(!preserveSubmitted){releaseSource();$retrySourceId=undefined;$photos.forEach(p=>URL.revokeObjectURL(p.url));}$photos=[];audio=null;$manual=false;$correction='';$photoMenu=false;$cameraOpen=false;}
 function restoreFailedCapture(){
   if(!$submittedSource||$submittedSource.correction)return;
   $inputText=$submittedSource.text;$photos=$submittedSource.photos;$retrySourceId=$submittedSource.id;
   $submittedSource=null;clearTimeout(pollTimer);++reviewRequest;
   if(!$templateMode){navigate(captureRoot,true);navigate("capture");}else navigate("capture");
 }
 // Keep the exact request and continuation while the user pauses an
 // uncertain upload. Resuming reuses its operation ID and never resubmits
 // a newly constructed correction against an already changed draft.
 let pausedRecognition=writable<(() => Promise<void>) | null>(null);
 async function sendRecognition(data:Record<string,unknown>,apply:(draft:Draft)=>Promise<void>){
   const resume=async()=>{
     recognitionInterrupted.set(false);
     clearTimeout(toastTimer);
     $toast='';
     try{
       const draft=await api<Draft>('recognize',data);
       $pausedRecognition=null;
       await apply(draft);
     }catch(e){if(!get(recognitionInterrupted))$pausedRecognition=null;throw e;}
   };
   $pausedRecognition=resume;
   await resume();
 }
 async function discardPausedRecognition(){
   // Close an unaccepted operation ID under the account lock before
   // canceling drafts; a delayed upload cannot then recreate the draft.
   await recoverOperation(true);
   $pausedRecognition=null;
   await leaveReview(true);
   recognitionInterrupted.set(false);
 }
 async function retryRecognition(group:Draft){
   await sendRecognition({id:group.id,version:group.version,retry:true},async draft=>{
     if($submittedSource?.id===group.id)$submittedSource.reported=false;
     await showDraft(draft);
   });
 }
 function finishRecognition(d:Draft){
   if($submittedSource?.id!==d.id||d.processing)return;
   if(d.error){if(!$submittedSource.reported){technicalEvent('recognition',$screen);notify(d.error,true);$submittedSource.reported=true;}if($submittedSource.correction)$correction=$submittedSource.text;}
   else {
     if($submittedSource.correction){
       $correction='';
       const before=$submittedSource.before;
       const parts:string[]=[];
       for(const g of $reviewGroups){
         const old=before.find(x=>x.id===g.id);
         if(!old){parts.push('Добавлено: '+groupName(g));continue;}
         const prev=editableItems(old),next=editableItems(g);
         if(old.pending&&!prev.length)prev.push(pendingFood(old));
         if(g.pending&&!next.length)next.push(pendingFood(g));
         const changes:string[]=[];
         for(let i=0;i<Math.min(prev.length,next.length);i++){
           const a=prev[i],b=next[i];
           if(a.name!==b.name)changes.push(b.name);
           if(a.amount!==b.amount||a.unit!==b.unit)changes.push(round(b.amount)+' '+units[b.unit]);
           for(const [key,label,unit] of metrics){const av=foodTotal(a,key),bv=foodTotal(b,key);if(av!==bv)changes.push(label.toLowerCase()+': '+bv+' '+unit);}
         }
         if(old.day!==g.day)changes.push('дата записи изменена');
         if(changes.length)parts.push(groupName(g)+': '+changes.join(', '));
       }
       if(parts.length)notify(parts.join('. '));
     }
     releaseSource();
     const incomplete=$reviewGroups.find(g=>!g.processing&&!g.error&&(g.pending||g.question||g.manual_input)&&!validItems(editableItems(g)));
     if(incomplete){applyDraft(incomplete);$items=editableItems(incomplete);if(!$items.length)$items=[pendingFood(incomplete)];$valueIndex=0;valueBefore=null;$valueEditor=true;}
   }
 }
 async function openCapture(mealId=''){
   if($busy)return;
   if($screen==='capture'){onBack();return;}
   if($recoveryLocal||$recoveryGroups.length){await perform(resumeFoodRecovery);return;}
   await perform(async()=>{
     await api('abandon_food',{groups:[]});$viewedEntry=null;$originalFood=null;$templateMode=false;$valueEditor=false;
     captureRoot=$screen;$captureDay=$screen==='stats'?$currentDay?.today:$currentDay?.id;
     $mealDay=$captureDay;resetCapture();$mealOverride=$mealPlan?.enabled&&$mealPlan.periods.some(p=>p.id===mealId)?mealId:'';manualStarted=new Date();$captureFoodTab='saved';$captureSearch='';
     [$meals,$recentFoods]=await Promise.all([api<Meal[]>('meals'),api<RecentFood[]>('recent_foods')]);
     navigate('capture');
   });
 }
 function startManual(){
   const chosenMeal=$mealOverride;
   resetCapture();$mealOverride=chosenMeal;manualStarted=new Date();activeDraft.set(null);$reviewGroups=[];
   reviewOrigin=$captureDay||$currentDay?.id;$items=[blankFood()];$manual=true;reviewDate='';$valueIndex=0;valueBefore=null;$valueEditor=true;navigate('review');
 }
 function addPhotos(files:ArrayLike<File>|null){if(!files)return;for(const file of Array.from(files)){if(file.size>12*1024*1024||$photos.length>=8||!file.type.startsWith('image/')){failure.set('До 8 фотографий по 12 МБ.');continue;}$photos=[...$photos,{file,url:URL.createObjectURL(file)}];}}
 function openPhotoMenu(){
   if($photos.length>=8){failure.set('До 8 фотографий по 12 МБ.');return;}
   if(document.activeElement instanceof HTMLElement)document.activeElement.blur();
   const platform=telegram?.platform?.toLowerCase();
   if(platform?.startsWith('android')||(!platform||platform==='unknown'||platform==='web'||platform==='weba'||platform==='webk')&&/Android/i.test(navigator.userAgent))$photoMenu=true;
   else $galleryInput?.click();
 }
 function choosePhoto(source:'camera'|'gallery'){
   $photoMenu=false;
   $cameraOpen=source==='camera';
   if(source==='gallery')$galleryInput?.click();
 }
 function stopRecording(){$voiceControl?.stop();}
 function removePhoto(i:number){URL.revokeObjectURL($photos[i].url);$photos=$photos.filter((_,j)=>i!==j);}
 function entryChanged(values:Food[],original:Food|null){const key=(f:Food)=>JSON.stringify([f.name,f.amount,f.unit,f.basis_amount,f.basis_unit,f.basis.kcal,f.basis.protein,f.basis.fat,f.basis.carbs,f.serving_mass??null,f.density??null,f.item_count??null]);return !original||!values[0]||key(values[0])!==key(original);}
 async function openEntry(e:Entry){
   $mealOverride='';manualStarted=new Date();captureRoot="diary";$templateMode=false;$editingMeal=null;$viewedEntry=e;$originalFood=canonicalBasis(e.data);$items=[structuredClone($originalFood)];$reviewGroups=[];activeDraft.set(null);$manual=true;$valueEditor=false;reviewOrigin=get(currentDay)?.id;navigate('review');
 }
 async function deleteEntry(e:Entry){
   const edit=get(activeDraft);
   if(edit?.kind==='edit')await api('entry_delete_edit',{id:edit.id,version:edit.version});
   else await api('entry_delete_now',{id:e.id,version:e.version});
   await finishReview(get(currentDay)?.id,false);notify('Запись удалена');
 }

 async function saveEditedMeal(){
   if(!validItems($items)||$items.length!==1)throw new Error('Проверьте блюдо.');
   $mealEditor=$items[0];$editingMeal=null;
   await saveMeal();
 }
 async function recognize(correctionMode=false){
   if(correctionMode)await flushReviewAmounts();
   const retryId=$retrySourceId;const epoch=sessionVersion();
   let encodedPhotos: string[];
   try {
     encodedPhotos = await Promise.all($photos.map(({file}, index) =>
       fileBase64(file).catch(() => {
         const label = $photos.length === 1 ? 'фото' : `фото №${index + 1}`;
         throw new Error(`Не удалось прочитать ${label}. Удалите его и прикрепите заново.`);
       }),
     ));
   } catch (error) {
     checkSession(epoch);
     technicalEvent('media',$screen);
     throw error;
   }
   const data:Record<string,unknown>={text:correctionMode?$correction:$inputText,photos:encodedPhotos,audio:audio?await fileBase64(audio):null,day:$captureDay||$currentDay?.id,...($templateMode?{template:true}:{})};
   if(retryId){const retryDraft=(await api<Draft[]>('drafts')).find(d=>d.id===retryId);if(!retryDraft)throw new Error('Запись больше недоступна.');Object.assign(data,{id:retryDraft.id,version:retryDraft.version});}
   if(correctionMode&&$manual&&!$viewedEntry){if(!validItems($items))throw new Error('Сначала заполните блюдо.');await stageManual();}
   if(correctionMode&&$viewedEntry&&!get(activeDraft)){activeDraft.set(await api<Draft>("entry_edit",{id:$viewedEntry.id,version:$viewedEntry.version}));$manual=false;}
   if(correctionMode&&!$viewedEntry&&$reviewGroups.length){
     await persistReview(true);
     const d=get(activeDraft)!;
     Object.assign(data,{id:d.id,version:d.version,groups:$reviewGroups.map(g=>({id:g.id,version:g.version}))});
   }else if(correctionMode&&$activeDraft){
     const d=$activeDraft;
     Object.assign(data,{id:d.id,version:d.version,...(reviewDate?{review_day:reviewDate}:{}),...(!sameItems(d)&&validItems($items)?{review_items:$items}:{})});
     if($items.length&&!sameItems(d)&&!validItems($items))throw new Error('Сначала заполните изменённые блюда.');
   }
   checkSession(epoch);const before=structuredClone($reviewGroups.length?$reviewGroups:get(activeDraft)?[get(activeDraft)!]:[]);
   await sendRecognition(data,async draft=>{
     releaseSource();$submittedSource={id:draft.id,text:String(data.text),correction:correctionMode,photos:[...$photos],before};resetCapture(true);
     $retrySourceId=undefined;if(!correctionMode&&draft.processing){activeDraft.set(draft);$reviewGroups=[draft];reviewOrigin=$captureDay;poll();}else await showDraft(draft);
   });
 }
 function poll(){
   clearTimeout(pollTimer);const request=reviewRequest;const id=get(activeDraft)?.id;
   pollTimer=window.setTimeout(async()=>{
     try{
       const drafts=await api<Draft[]>('drafts');
       if(request!==reviewRequest||!['review','capture'].includes(get(screen))||get(activeDraft)?.id!==id)return;
       $reviewGroups=drafts.filter(d=>get(activeDraft)?.kind==='edit'?d.id===id:d.kind==='food');
       const draft=$reviewGroups.find(d=>d.id===id);
       if(!draft){if($reviewGroups[0])await showDraft($reviewGroups[0],drafts);else{await finishReview(reviewOrigin,false);notify('Запись больше недоступна.');}return;}
       if(!draft.processing&&get(screen)==='capture'){await showDraft(draft,drafts);return;}
       applyDraft(draft);finishRecognition(draft);if(draft.processing)poll();
     }catch(e){if(request===reviewRequest&&['review','capture'].includes(get(screen))){if(!(e instanceof UncertainOperationError))error(e);if(get(activeDraft)?.processing)poll();}}
   },1400);
 }
 function resetReview(){
   resetCapture();activeDraft.set(null);
   $items=[];$reviewGroups=[];reviewDate='';$reviewLoading=false;ambiguousGroup=null;
   $viewedEntry=null;$originalFood=null;$valueEditor=false;valueBefore=null;
 }
 async function leaveReview(forceAbandon=false){
   ++reviewRequest;clearTimeout(pollTimer);
   const active=get(activeDraft);
   if($viewedEntry){
     // Only the edit belongs to this screen. A pending recognition may have
     // advanced its version while we were waiting for cancellation.
     if(active?.kind==='edit'){
       const edit=forceAbandon||active.processing
         ?(await api<Draft[]>('drafts')).find(d=>d.id===active.id)
         :active;
       if(edit)await api('draft_cancel',{id:edit.id,version:edit.version});
     }
   }else if(forceAbandon||active||$reviewGroups.length){
     const groups=recoverableFood($reviewGroups);
     const checkVersions=!forceAbandon&&!active?.processing&&!$templateMode&&groups.length&&!groups.some(d=>d.processing);
     await api('abandon_food',checkVersions?{groups:groups.map(d=>({id:d.id,version:d.version}))}:{});
   }
   if(ownsCaptureDraft()){recoveryLoaded=false;await forgetLocalFoodDraft();}
   if($templateMode)await refreshMealsInPlace();
   resetReview();
   if($templateMode){
     $templateMode=false;$editingMeal=null;$mealEditor=null;
     if(suspendedCapture){
       const previous=suspendedCapture;
       suspendedCapture=null;
       $inputText=previous.text;$photos=previous.photos;audio=previous.audio;
       $mealOverride=previous.meal;manualStarted=previous.started;
       while(get(stack).length>previous.depth)back();
     }else{
       while(get(screen)!=='meal'&&get(stack).includes('meal'))back();
       if(get(screen)!=='meal'){navigate('diary',true);navigate('meal');}
     }
   }else navigate(captureRoot==='stats'?'stats':'diary',true);
   recoveryLoaded=true;
 }
 function emptyManual(values:Food[],isManual:boolean,template:boolean,existing:Entry|null,draft:Draft|null,groups:Draft[],amounts:Record<string,string>,extra:string,date:string){
   return isManual&&!template&&!existing&&!draft&&!groups.length&&!Object.keys(amounts).length&&!extra.trim()&&!date&&values.length===1&&!entryChanged(values,blankFood());
 }
 function askCancel(){if(emptyManual($items,$manual,$templateMode,$viewedEntry,$activeDraft,$reviewGroups,$reviewAmounts,$correction,reviewDate)){void perform(leaveReview);return;}$confirmAction={title:'Отменить запись?',destructive:true,description:'Несохранённые изменения будут потеряны.',run:leaveReview};}
 async function excludeGroup(group:Draft){
   if($reviewGroups.length<2||$reviewLoading)return;
   const isActive=group.id===get(activeDraft)?.id;
   if(!isActive)await persistReview(true);
   await api('draft_cancel',{id:group.id,version:group.version});
   $reviewAmounts=Object.fromEntries(Object.entries($reviewAmounts).filter(([k])=>!k.startsWith(group.id+':')));
   if(isActive){$valueEditor=false;valueBefore=null;}
   $reviewGroups=$reviewGroups.filter(d=>d.id!==group.id);
   await showDraft($reviewGroups.find(d=>d.id===get(activeDraft)?.id)||$reviewGroups[0]);
 }
 async function excludeItem(index:number){
   if($reviewLoading||$recording||$transcribing)return;
   if($items.length===1){if($reviewGroups.length>1&&$activeDraft)await excludeGroup($activeDraft);return;}
   const remaining=$items.filter((_,i)=>i!==index);
   if(!validItems(remaining)){failure.set('Сначала заполните оставшиеся блюда.');return;}
   {
     const d=get(activeDraft);
     if(!d){$items=remaining;return;}
     const updated=await api<Draft>('draft_update',{id:d.id,version:d.version,items:remaining,...(reviewDate?{day:reviewDate}:{})});
     applyDraft(updated);$reviewGroups=$reviewGroups.map(g=>g.id===updated.id?updated:g);
   }
 }
 function foodTotal(item:Food,key:keyof Food['basis']){try{return round(total(item)[key]);}catch{return '—';}}
 async function persistReview(allowCorrection=false){
   applyReviewAmounts();
   const d=get(activeDraft);
   if(!d||d.processing)return d;
   if(!allowCorrection&&($correction.trim()||audio||$photos.length||$recording||$transcribing))throw new Error('Сначала отправьте или удалите уточнение.');
   let updated=d;
   if(!sameItems(d)){
     if(validItems($items))updated=await api<Draft>('draft_update',{id:d.id,version:d.version,items:$items,...(reviewDate?{day:reviewDate}:{})});
     else if(d.kind==='food'&&$items.length===1)updated=await api<Draft>('draft_save_input',{id:d.id,version:d.version,item:$items[0],...(reviewDate?{day:reviewDate}:{})});
     else throw new Error('Сначала заполните изменённые блюда.');
   }else if(reviewDate)updated=await api<Draft>('draft_date',{id:d.id,version:d.version,day:reviewDate});
   applyDraft(updated);$reviewGroups=$reviewGroups.map(g=>g.id===updated.id?updated:g);
   return updated;
 }
 async function switchGroup(next:Draft){
   if(get(activeDraft)?.id===next.id)return;
   await persistReview(true);applyDraft($reviewGroups.find(g=>g.id===next.id)||next);
 }
 async function editValue(group:Draft|null,index:number){
   if(group)await switchGroup(group);
   applyReviewAmounts();
   $valueIndex=index;valueBefore=structuredClone($items[index]);$valueEditor=true;
 }
 async function acceptValue(){
   if(!validItems($items))throw new Error('Проверьте название, количество и значения.');
   if(get(activeDraft))await persistReview(true);
   $valueEditor=false;valueBefore=null;
 }
 async function excludeValue(group:Draft|null,index:number){
   const key=reviewAmountKey(group,index);$reviewAmounts=Object.fromEntries(Object.entries($reviewAmounts).filter(([k])=>k!==key));
   if(group)await switchGroup(group);applyReviewAmounts();
   if($items.length===1&&$reviewGroups.length<=1){askCancel();return;}
   await excludeItem(index);
 }
 async function changeReviewDay(group:Draft,day:string){
   await switchGroup(group);
   ambiguousGroup=group;reviewDate=day;await persistReview(true);ambiguousGroup=null;
 }
 function pendingFood(group:Draft):Food{
   const p=group.pending||{};
   return {...blankFood(),name:String(p.name||group.candidate_hint||''),amount:p.amount==null?NaN:Number(p.amount),basis_amount:Number(p.basis_amount||100),basis:Object.fromEntries(metrics.map(([key])=>[key,(p.nutrition as Record<string,number|null>|undefined)?.[key]??NaN])) as Food['basis'],unit:(p.unit||p.basis_unit||'g') as Food['unit'],basis_unit:(p.basis_unit||'g') as Food['unit'],serving_mass:p.serving_mass==null?null:Number(p.serving_mass),density:p.density==null?null:Number(p.density),item_count:p.count==null?null:Number(p.count)};
 }
 async function editMissing(group:Draft){
   await switchGroup(group);$items=[pendingFood(group)];$valueIndex=0;valueBefore=null;$valueEditor=true;
 }
 function reviewAmountKey(group:Draft|null,index:number){return (group?.id||'local')+':'+index;}
 function displayReviewFood(food:Food,group:Draft|null,index:number,amounts:Record<string,string>):Food{
   const raw=amounts[reviewAmountKey(group,index)];
   return raw===undefined?food:withPortion(food,raw)||{...food,amount:NaN};
 }
 function applyReviewAmounts(){
   const group=$reviewGroups.length?get(activeDraft):null;const prefix=(group?.id||'local')+':';
   if(!Object.keys($reviewAmounts).some(key=>key.startsWith(prefix)))return;
   const adjusted=$items.map((food,i)=>displayReviewFood(food,group,i,$reviewAmounts));
   if(!validItems(adjusted))throw new Error('Проверьте количество.');
   $items=adjusted;$reviewAmounts=Object.fromEntries(Object.entries($reviewAmounts).filter(([k])=>!k.startsWith(prefix)));
 }
 async function flushReviewAmounts(){
   if($invalidAmounts)throw new Error('Проверьте количество.');
   const groupIds=new Set(Object.keys($reviewAmounts).map(k=>k.split(':')[0]));
   applyReviewAmounts();
   for(const group of $reviewGroups){if(groupIds.has(group.id)&&group.id!==get(activeDraft)?.id){await switchGroup(group);await persistReview(true);}}
 }
 function replaceItem(index:number,food:Food){$items=$items.map((old,i)=>i===index?food:old);}
 function combine(){try{if($items.length<2)return;const sum={kcal:0,protein:0,fat:0,carbs:0};for(const item of $items){const value=total(item);for(const [key] of metrics){if(!Number.isFinite(value[key]))throw new Error('Сначала заполните пищевую ценность.');sum[key]+=value[key];}}const mass=$items.map(x=>x.unit==='g'?x.amount:x.unit==='ml'&&x.density?x.amount*x.density:x.unit==='serving'&&x.serving_mass?x.amount*x.serving_mass:null);const grams=mass.every(x=>x!==null)?mass.reduce<number>((a,x)=>a+(x||0),0):null;$items=[canonicalBasis({...blankFood(),name:$items.map(x=>x.name).join(' + ').slice(0,120),amount:grams||1,unit:grams?'g':'serving',basis_amount:grams||1,basis_unit:grams?'g':'serving',basis:sum,serving_mass:grams})];}catch(e){error(e);}}
 function validItems(values:Food[]){return values.length>0&&values.every(i=>{try{return !!i.name.trim()&&!["нет названия","продукт с этикетки","продукт по штрихкоду"].includes(i.name.trim().toLowerCase())&&i.amount>0&&i.basis_amount>0&&[i.density,i.serving_mass].every(v=>v==null||Number.isFinite(v)&&v>0)&&Object.values(total(i)).every(v=>Number.isFinite(v)&&v>=0);}catch{return false;}});}
 function readyGroup(group:Draft){return group.kind==='food'&&!group.processing&&!group.pending&&!group.question&&!group.manual_input&&!group.ambiguous?.length&&!!group.day&&validItems(group.items||[]);}
 $: $readyCount=$reviewGroups.filter(g=>g.id!==$activeDraft?.id&&readyGroup(g)).length;
 async function stageManual(){
   const ds=await api<Draft[]>('manual_prepare',{items:$items,day:reviewDate||$captureDay||$currentDay?.id,origin:$captureDay||$currentDay?.id,...($templateMode?{template:true}:{})});
   $manual=false;$reviewGroups=ds;reviewOrigin=$captureDay||$currentDay?.id;applyDraft(ds[0]);return ds;
 }
 async function combineReview(){await flushReviewAmounts();
   await persistReview(true);
   const groups=$reviewGroups;
   if(groups.length>1){
     const result=await api<Draft>('draft_combine',{groups:groups.map(g=>({id:g.id,version:g.version}))});
     await showDraft(result);
   }else if($items.length>1){combine();if(get(activeDraft))await persistReview(true);}
 }
 async function finishReview(destination?:string,saved=true){
   ++reviewRequest;clearTimeout(pollTimer);
   recoveryLoaded=false;
   if(ownsCaptureDraft())await forgetLocalFoodDraft();
   try{await refresh(destination||$currentDay?.id);}
   finally{
     $captureDay=undefined;navigate('diary',true);
     resetReview();recoveryLoaded=true;
   }
   if(saved)notify('Запись сохранена');
   offers=await api('offers');
 }
 async function confirmFood(){
   await flushReviewAmounts();
   let draft=get(activeDraft);
   if($viewedEntry&&!draft&&!$mealChanged&&!entryChanged($items,$originalFood))return;
   if($viewedEntry&&!draft){
     if($correction.trim()||audio||$photos.length||$recording||$transcribing)throw new Error('Сначала отправьте или удалите уточнение.');
     if(!validItems($items)||(!$mealChanged&&!entryChanged($items,$originalFood)))return;
     const result=await api<{day:string}>('entry_update',{id:$viewedEntry.id,version:$viewedEntry.version,food:$items[0],...($mealChanged?{meal_id:$mealOverride}:{})});
     await finishReview(result.day);return;
   }
   if($templateMode){
     if($reviewLoading||draft?.processing)throw new Error('Дождитесь загрузки блюда.');
     if($correction.trim()||audio||$photos.length||$recording||$transcribing)throw new Error('Сначала отправьте или удалите уточнение.');
     if(draft){draft=await persistReview();if(!$reviewGroups.every(readyGroup))throw new Error('Проверьте все блюда.');}
     const foods=$manual?$items:$reviewGroups.flatMap(g=>g.id===draft?.id?$items:editableItems(g));
     if(!validItems(foods))throw new Error('Проверьте блюда.');
     if(foods.length>1)throw new Error('Объедините блюда или оставьте одну позицию.');
     $items=foods;$mealEditor=$items[0];await saveMeal();
     return;
   }
   if($reviewLoading)throw new Error('Дождитесь загрузки блюд.');
   if(draft?.kind==='edit'){
     if($correction.trim()||audio||$photos.length||$recording||$transcribing)throw new Error('Сначала отправьте или удалите уточнение.');
     if(!validItems($items))throw new Error('Заполните блюдо.');
     const result=await api<{day:string}>('confirm_food',{items:$items,id:draft.id,version:draft.version,...(reviewDate?{day:reviewDate}:{}),...($mealChanged?{meal_id:$mealOverride}:{})});
     await finishReview(result.day);return;
   }
   const chosenMeal=$mealOverride||($manual?$selection:'');
   if($manual){await stageManual();draft=get(activeDraft);}
   else draft=await persistReview();
   const groups=$reviewGroups.filter(d=>readyGroup(d));
   if(groups.length!==$reviewGroups.length)throw new Error('Проверьте все блюда или исключите неполные позиции.');
   if(!groups.length)throw new Error('Нет готовых блюд. Проверьте название, порцию и пищевую ценность.');
   const result=await api<{day:string}>('food_review_save',{groups:groups.map(d=>({id:d.id,version:d.version})),origin:reviewOrigin||$currentDay?.id,...($mealPlan?.enabled&&chosenMeal?{meal_id:chosenMeal}:{})});
   await finishReview(result.day);
 }
 async function doEntry(action:string){if(!$entry)return;const selected=$entry;const draft=await api<Draft>(action,{id:selected.id,version:selected.version,day:entryDay||$currentDay?.id});$entry=null;if(action==='entry_edit'||action==='entry_repeat')await showDraft(draft);else $confirmation=draft;}
 async function confirmDraft(){if(!$confirmation)return;await api('confirm',{id:$confirmation.id,version:$confirmation.version});$confirmation=null;await refresh($currentDay?.id);if(get(screen)==='target'){$energy=await api('energy');loadPins();}notify('Изменения сохранены');}
 async function logWeight(measurement?:Entry){const result=await api<{draft?:Draft}>('weight',{value:number($entryWeight),day:$currentDay?.id,...(measurement?{id:measurement.id,version:measurement.version}:{})});if(result.draft)$confirmation=result.draft;else{$entryWeight='';await refresh($currentDay?.id);notify('Вес записан');}}
 async function openMeals(){$mealOverride='';manualStarted=new Date();$meals=await api('meals');$mealDay=$screen==='capture'?$captureDay:$screen==='stats'?$currentDay?.today:$currentDay?.id;$mealEditor=null;$editingMeal=null;$search='';navigate('meal');}
 async function refreshMealsInPlace(){
   const fresh=await api<Meal[]>('meals');
   const byId=new Map(fresh.map(meal=>[meal.id,meal]));
   const retained=$meals.flatMap(meal=>{
     const updated=byId.get(meal.id);
     byId.delete(meal.id);
     return updated?[updated]:[];
   });
   $meals=[...retained,...byId.values()];if($meals.length<7)$search='';
 }
 function suspendMealCapture(){
   if($screen==='capture'){
     suspendedCapture={text:$inputText,photos:$photos,audio,meal:$mealOverride,started:manualStarted,depth:get(stack).length};
     $photos=[];
   }
 }
 function createSavedMeal(){
   suspendMealCapture();
   resetCapture();$templateMode=true;$editingMeal=null;$viewedEntry=null;$originalFood=null;
   $items=[];$reviewGroups=[];activeDraft.set(null);reviewDate='';$valueEditor=false;
   $captureDay=$mealDay||$currentDay?.id;
   navigate('capture');
 }
 function editSavedMeal(meal:Meal){
   suspendMealCapture();resetCapture();$templateMode=true;$viewedEntry=null;$originalFood=canonicalBasis(meal.food);
   $editingMeal=meal;$items=[structuredClone($originalFood)];$manual=true;$reviewGroups=[];reviewDate='';
   $valueEditor=false;valueBefore=null;$captureDay=$mealDay||$currentDay?.id;reviewOrigin=$captureDay;
   activeDraft.set(null);navigate('review');
 }
 async function deleteSavedMeal(meal:Meal){
   await api('meal_delete',{id:meal.id,version:meal.version});
   await leaveReview();offers=await api('offers');notify('Блюдо удалено');
 }
 function withPortion(food:Food,raw:string):Food|null{
   try{
     if(!/^(?:\d+(?:[.,]\d*)?|[.,]\d+)$/.test(raw.trim()))return null;
     const amount=number(raw);
     if(amount<=0||amount>100000)return null;
     const adjusted={...food,amount,...(amount!==food.amount?{item_count:null}:{})};
     if(Object.values(total(adjusted)).some(value=>!Number.isFinite(value)||value<0||value>1000000))return null;
     return adjusted;
   }catch{return null;}
 }
 function openMealPortion(meal:RecentFood,recent=false){
   if($busy||$recording||$transcribing)return;
   $portionDraft={meal,recent,day:$mealDay||$currentDay?.id,mealId:$mealPlan?.enabled?($mealOverride||localMeal($mealPlan,$boot?.clock?.zone,manualStarted)):'',scrollTop:$screen==='capture'?$capturePanel?.scrollTop||0:0};
   $portionAmount=String(meal.food.amount).replace('.',',');
   navigate('portion');
 }
 async function returnFromPortion(){
   const scrollTop=$portionDraft?.scrollTop||0;
   if(document.activeElement instanceof HTMLElement)document.activeElement.blur();
   $portionDraft=null;$portionAmount='';back();
   await tick();
   if(get(screen)==='capture'&&$capturePanel)$capturePanel.scrollTop=scrollTop;
 }
 async function logMeal(){
   if(!$portionDraft||!$portionFood)return;
   const {meal,day,mealId}=$portionDraft;
   await api($portionDraft.recent?'entry_repeat_now':'meal_log',{id:meal.id,version:meal.version,amount:$portionFood.amount,day,...(mealId?{meal_id:mealId}:{})});
   // The write is committed; leave the form before any follow-up reads.
   await returnFromPortion();
   await refresh($currentDay?.id||$mealDay);
   if(get(screen)==='capture')$recentFoods=await api<RecentFood[]>('recent_foods');
   offers=await api('offers');
   notify('Запись сохранена');
 }
 async function logRecentFood(food:RecentFood){
   const chosenMeal=$mealOverride||localMeal($mealPlan,$boot?.clock?.zone,manualStarted);
   await api('entry_repeat_now',{id:food.id,version:food.version,day:$captureDay||$currentDay?.id,...($mealPlan?.enabled&&chosenMeal?{meal_id:chosenMeal}:{})});
   await refresh($currentDay?.id);
   $recentFoods=await api<RecentFood[]>('recent_foods');
   offers=await api('offers');notify('Запись сохранена');
 }
 async function reviewRecentFood(food:RecentFood){
   const chosenMeal=$mealOverride||localMeal($mealPlan,$boot?.clock?.zone,manualStarted);
   const draft=await api<Draft>('entry_repeat',{id:food.id,version:food.version,day:$captureDay||$currentDay?.id});
   resetCapture();$mealOverride=chosenMeal;manualStarted=new Date();
   $viewedEntry=null;$originalFood=null;$editingMeal=null;$templateMode=false;$valueEditor=false;
   await showDraft(draft);
 }
 function openRecentFood(food:RecentFood){
   if($inputText.trim()||$photos.length||audio){
     $confirmAction={title:'Отменить введённое описание?',description:'Введённые данные не сохранятся. Откроется повторная запись блюда.',run:()=>reviewRecentFood(food)};
   }else void perform(()=>reviewRecentFood(food));
 }
 async function saveMeal(separate=false,replace?:Meal,reuse?:Meal){
   if(!$mealEditor)return;
   const existing=replace||$editingMeal;
   const result=await api('meal_save',{food:$mealEditor,...(existing?{id:existing.id,version:existing.version}:{}),separate:separate||!!replace,...(reuse?{reuse:{id:reuse.id,version:reuse.version}}:{}),...($templateMode&&get(activeDraft)?{review:$reviewGroups.map(g=>({id:g.id,version:g.version}))}:{})});
   if(result.duplicate){$duplicateMeal=result.duplicate;return;}
   $duplicateMeal=null;$mealEditor=null;$editingMeal=null;offers=await api('offers');
   if($templateMode)await leaveReview();
   notify(result.existing?'Такое блюдо уже сохранено':'Блюдо сохранено');
 }
 async function openStats(restoreTop=0){
   if(get(screen)!=='stats'){
     historyOffsets.set({weight:0,kcal:0});
     navigate('stats',true);
   }
   $historyLoading=true;
   $historyFailed=false;
   try{
     const points=await api<HistoryPoint[]>('history',{period:0,minimum:366,intraday:true});
     if(points.at(-1)?.day!==$recentHistory.at(-1)?.day)historyOffsets.set({weight:0,kcal:0});
     $recentHistory=points;
   }catch(error){
     $historyFailed=true;
     throw error;
   }finally{$historyLoading=false;}
   if(restoreTop){
     // Back initially renders the loading state, which is too short to scroll.
     await tick();
     if(get(screen)==='stats')window.scrollTo(0,restoreTop);
   }
 }
 function loadPins(){$pins=Object.fromEntries(metrics.map(([key])=>[key,$energy?.pins[key]?.toString()||'']));$targetEditor=null;}
 async function openTarget(){$expenditureHelp=false;$energy=await api('energy');loadPins();if(get(screen)!=='target')navigate('target');}
 function openTargetEditor(key:string){
   $targetEditor={key,automatic:!$pins[key],value:$pins[key]||String($energy?.target?.[key]??'')};
 }
 function applyTargetEditor(){
   if(!$targetEditor||!$targetEditorValid)return;
   $pins={...$pins,[$targetEditor.key]:$targetEditor.automatic?'':String(Number($targetEditor.value))};$targetEditor=null;
 }
 function leaveTarget(){
   if($pinsDirty)askSettingsConfirm('Выйти без сохранения?','Изменения целей питания не сохранятся.','Выйти',()=>{loadPins();back();});
   else back();
 }
 async function openProposal(id:string){
   $retryProposal=null;$destinationLoading='Загружаем предложение…';
   try{await openTarget();$confirmation=await api<Draft>('proposal_get',{id});}
   catch(e){if(e instanceof UncertainOperationError)$retryProposal=id;throw e;}
   finally{$destinationLoading='';}
 }
 async function openAdmin(){openSettingsPage('admin');}

 async function targetPreview(){const values=Object.fromEntries(Object.entries($pins).filter(([,v])=>v.trim()).map(([k,v])=>[k,number(v)]));$confirmation=await api('target_preview',{pins:values});}
 function reportRange(value:{start:string;end:string}){
   const fmt=(v:string)=>new Date(v+'T12:00:00Z').toLocaleDateString('ru-RU',{day:'numeric',month:'long',timeZone:'UTC'});return value.start===value.end?fmt(value.start):value.start.slice(0,7)===value.end.slice(0,7)?Number(value.start.slice(8,10))+'–'+fmt(value.end):fmt(value.start)+' – '+fmt(value.end);
 }
 async function loadReportList(){$reports=await api('reports');const status=await api<{status:string;range?:{start:string;end:string}}>('report_status',{include_range:true});$reportStatus=status.status;$reportPreview=status.range||null;}
 async function showReport(id:string){reportListTop=window.scrollY;$report=await api('report_get',{id});window.scrollTo(0,0);}
 async function enterReports(detail:Report|null){
   $report=null;
   reportListTop=0;
   navigate('report');
   // Render the actual Back destination for a linked report before the next paint.
   if(detail){await tick();$report=detail;}
 }
 async function openReport(id?:string){
   let detail:Report|null=null;
   if(id){
     const linked=$boot?.personal_available?await api<Report|null>('report_get',{id,allow_missing:true}):null;
     detail=linked??await api<Report|null>('release_report')??sampleReport;
   }
   if($boot?.personal_available)await loadReportList();
   await enterReports(detail);
 }
 async function openReleaseReport(){
   const current=await api<Report|null>('release_report');
   if($boot?.personal_available)await loadReportList();
   await dismissUpdate();
   await enterReports(current??sampleReport);
 }
 async function createReport(){
   reportListTop=window.scrollY;
   try{
     const created=await api<Report>('report',{period:7});
     // Include the acknowledged report in the list preview while the list refreshes.
     $reports=[created,...$reports];
     $reportStatus='duplicate';
     await tick();
     $report=created;
     window.scrollTo(0,0);
   }finally{await loadReportList();}
 }
 function loadSettings(){const b=$boot;$zone=b?.profile?.zone||b?.clock?.zone||$profile.zone;const minutes=b?.profile?.boundary_minute??b?.clock?.minute??240;$boundary=clockText(minutes);const w=b?.settings.weight;$weightTime=String(w?.hour??8).padStart(2,'0')+':'+String(w?.minute??0).padStart(2,'0');$weightDays=w?.weekdays||[0,1,2,3,4,5,6];$weightEnabled=w?.enabled===true;$weightGap=b?.settings.weight_gap!==false;const r=b?.settings.report;$reportTime=String(r?.hour??20).padStart(2,'0')+':'+String(r?.minute??0).padStart(2,'0');$reportPeriod=r?.period??7;$reportWeekday=r?.weekday??6;}
 function openSettings(){$retryProposal=null;$settingsPage='';loadSettings();if(get(screen)!=='settings')navigate('settings');}
 function openSettingsPage(page:string){settingsTop=window.scrollY;$settingsPage=page;$mealSettingsTitle='Приёмы пищи';$mealSettingsDirty=false;window.scrollTo(0,0);failure.set('');}
 function leaveSettingsPage(){
   if($settingsPage==='meals'&&$mealSettings?.back())return;
   if($settingsPage==='admin'&&$adminPanel?.back())return;
   $settingsPage='';$mealSettingsDirty=false;failure.set('');
   requestAnimationFrame(()=>window.scrollTo(0,settingsTop));
 }
 async function settings(data:Record<string,unknown>){try{await api('settings',data);const b=await refresh($currentDay?.id);profileBase=b.profile_version;}finally{loadSettings();}}
 function changeWeightRecording(enabled:boolean){if(enabled===$boot?.weight_recording)return;askSettingsConfirm(enabled?'Включить запись веса?':'Отключить запись веса?',enabled?'Начнётся новый период наблюдения.':'Записи и текущие цели питания сохранятся. Уточнение расхода энергии, отчёты и напоминания о взвешивании остановятся.',enabled?'Включить':'Отключить',()=>settings({weight_recording:enabled}));}
 function changeBoundary(minute:number){void perform(async()=>{try{await settings({clock:[$zone,minute]});}finally{$boundaryRevision++;}});}
 function changeWeightDay(day:number){
   if($busy)return;
   if($weightDays.includes(day)&&$weightDays.length===1)return;
   changeNotification('weight',{weekdays:$weightDays.includes(day)?$weightDays.filter(d=>d!==day):[...$weightDays,day].sort((a,b)=>a-b)});
 }
 function changeNotification(key:'weight'|'report',change:Record<string,unknown>){
   const value=key==='weight'?{enabled:$weightEnabled,weekdays:$weightDays,...clockParts($weightTime)}:{period:$reportPeriod,weekday:$reportWeekday,...clockParts($reportTime)};
   void perform(()=>settings({schedules:[[key,{...value,...change}]]}));
 }
 function changeNotificationTime(key:'weight'|'report',value:string){
   if(!/^([01]\d|2[0-3]):[0-5]\d$/.test(value))return false;
   if(key==='weight')$weightTime=value;else $reportTime=value;
   changeNotification(key,clockParts(value));
   return true;
 }
 function clockParts(value:string){const [hour,minute]=value.split(':').map(Number);return {hour,minute};}
 async function exportData(){const data=await api('export');const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download='nutrium-data.json';a.click();window.setTimeout(()=>URL.revokeObjectURL(url),2000);}
 function showFeedback(){
   if($boot?.access==='blocked')return;
   if($feedback)return;
   const overlay=$recognitionInterrupted?'recognition':$cameraOpen?'camera':$photoMenu?'photo_source':$showUpdate?'update':$confirmation||$confirmAction?'confirmation':$duplicateMeal?'duplicate_meal':$weightDialog||$entry?'weight':$targetEditor?'target':$screen==='capture'?'capture':'none';
   $feedbackDiagnostics=captureDiagnostics({design:rendererId,screen:$screen,overlay,settings_page:$screen==='settings'?$settingsPage:'',grouped_meals:$mealPlan?.enabled,telegram,keyboard_inset:$keyboardInset});
   $feedback=true;$feedbackError='';
 }
 function clearFeedbackImages(){$feedbackImages.forEach(({url})=>URL.revokeObjectURL(url));$feedbackImages=[];}
 function addFeedbackImages(event:Event){
   const input=event.currentTarget as HTMLInputElement;
   const files=Array.from(input.files||[]);
   input.value='';
   if($feedbackImages.length+files.length>5){$feedbackError='Добавьте не больше пяти снимков.';return;}
   if(files.some(file=>file.size>12*1024*1024||!file.type.startsWith('image/'))){
     $feedbackError='Выберите изображения размером до 12 МБ каждое.';return;
   }
   $feedbackError='';
   $feedbackImages=[...$feedbackImages,...files.map(file=>({file,url:URL.createObjectURL(file)}))];
 }
 function removeFeedbackImage(url:string){
   URL.revokeObjectURL(url);$feedbackImages=$feedbackImages.filter(image=>image.url!==url);
 }
 async function sendFeedback(){
   if($feedbackBusy)return;
   $feedbackBusy=true;$feedbackError='';
   const epoch=sessionVersion(),text=$feedbackText,diagnostics=$includeFeedbackDiagnostics?$feedbackDiagnostics:null;
   try{
     const images=await Promise.all($feedbackImages.map(({file})=>fileBase64(file)));
     checkSession(epoch);
     await api('feedback',{text,images,diagnostics});
     checkSession(epoch);
     $feedback=false;$feedbackText='';clearFeedbackImages();$feedbackDiagnostics=null;$includeFeedbackDiagnostics=true;notify('Спасибо! Отзыв отправлен.');
   }catch(e){if(epoch===sessionVersion())$feedbackError=(e as Error).message;}finally{$feedbackBusy=false;}
 }
 /** Keep the existing docked controls by default; review and floating
  * sheet controls may be relocated without opening feedback on release. */
 function movableFeedback(node:HTMLElement,enabled=true){
   const surface=node.closest<HTMLElement>('.feedback-fab')||node;
   const floating=surface!==node;
   const touchAction=node.style.touchAction;
   const excluded=node.hasAttribute('data-nutrium-gesture-exclude');
   let placeholder:HTMLElement|undefined;
   let drag:{id:number;x:number;y:number;left:number;top:number;before:{x:number;y:number}|null;moved:boolean}|null=null;
   let suppress=false;
   function position(value:{x:number;y:number}|null){
     if(enabled&&value){
       if(!surface.hasAttribute('data-nutrium-feedback-moved')){
         const rect=surface.getBoundingClientRect();
         surface.style.setProperty('--feedback-width',rect.width+'px');
         surface.style.setProperty('--feedback-height',rect.height+'px');
         if(!floating){
           placeholder=document.createElement('span');placeholder.setAttribute('aria-hidden','true');
           placeholder.style.cssText='display:block;flex:none;width:'+rect.width+'px;height:'+rect.height+'px;pointer-events:none';
           surface.before(placeholder);
         }
       }
       surface.style.setProperty('--movable-feedback-x',value.x+'px');
       surface.style.setProperty('--movable-feedback-y',value.y+'px');
       surface.setAttribute('data-nutrium-feedback-moved','');
     }else{
       surface.removeAttribute('data-nutrium-feedback-moved');placeholder?.remove();placeholder=undefined;
     }
   }
   function sync(){
     node.style.touchAction=enabled?'none':touchAction;
     if(enabled)node.setAttribute('data-nutrium-gesture-exclude','');
     else if(!excluded)node.removeAttribute('data-nutrium-gesture-exclude');
     position(get(feedbackPosition));
   }
   function start(e:PointerEvent){
     suppress=false;
     if(!enabled||e.button!==0||!e.isPrimary)return;
     const rect=surface.getBoundingClientRect();
     drag={id:e.pointerId,x:e.clientX,y:e.clientY,left:rect.left,top:rect.top,before:get(feedbackPosition),moved:false};
     node.setPointerCapture(e.pointerId);
   }
   function move(e:PointerEvent){
     if(!drag||e.pointerId!==drag.id)return;
     const dx=e.clientX-drag.x,dy=e.clientY-drag.y;
     if(!drag.moved&&Math.hypot(dx,dy)<6)return;
     drag.moved=true;suppress=true;e.preventDefault();
     feedbackPosition.set({x:drag.left+dx,y:drag.top+dy});
   }
   function end(e:PointerEvent){
     if(!drag||e.pointerId!==drag.id)return;
     if(drag.moved){
       if(e.type==='pointercancel')feedbackPosition.set(drag.before);
       else{
         const rect=surface.getBoundingClientRect();
         feedbackPosition.set({x:rect.left,y:rect.top});
         try{localStorage.setItem('nutrium.feedbackPosition',JSON.stringify(get(feedbackPosition)));}catch{}
       }
     }
     drag=null;
   }
   function click(e:MouseEvent){if(suppress&&e.detail!==0){suppress=false;e.preventDefault();e.stopImmediatePropagation();}}
   const unsubscribe=feedbackPosition.subscribe(position);
   node.addEventListener('pointerdown',start);node.addEventListener('pointermove',move);node.addEventListener('pointerup',end);node.addEventListener('pointercancel',end);node.addEventListener('click',click,true);
   sync();
   return {update(value:boolean){enabled=value;sync();},destroy(){
     unsubscribe();enabled=false;sync();
     node.removeEventListener('pointerdown',start);node.removeEventListener('pointermove',move);node.removeEventListener('pointerup',end);node.removeEventListener('pointercancel',end);node.removeEventListener('click',click,true);
   }};
 }
 // Send at most one snapshot at a time. Resolve uncertain writes using their
 // original receipt before sending newer answers, and drain before leaving.
 function flushSurvey():Promise<void>{
   clearTimeout(surveySaveTimer);
   if($surveySaveTask)return $surveySaveTask;
   if($surveySaveError===SURVEY_CONFLICT)return Promise.reject(new Error(SURVEY_CONFLICT));
   const epoch=sessionVersion();
   $surveySaveError='';
   const task=(async()=>{
     while(surveyRetry!==null||surveySaved!==JSON.stringify($surveyAnswers)){
       checkSession(epoch);
       const snapshot=surveyRetry??JSON.stringify($surveyAnswers);
       try{const result=await api<{revision:number}>('survey_save',{answers:JSON.parse(snapshot),revision:surveyRevision});checkSession(epoch);surveyRevision=result.revision;}
       catch(e){checkSession(epoch);surveyRetry=e instanceof UncertainOperationError?snapshot:null;$surveySaveError=(e as Error).message;throw e;}
       checkSession(epoch);
       surveySaved=snapshot;surveyRetry=null;
     }
     surveyDirty=false;
   })().finally(()=>{if($surveySaveTask===task)$surveySaveTask=null;});
   $surveySaveTask=task;
   return task;
 }
 function queueSurveySave(delay=0){
   surveyDirty=true;clearTimeout(surveySaveTimer);
   const epoch=sessionVersion();
   surveySaveTimer=window.setTimeout(()=>{void flushSurvey().catch(e=>{if(sessionVersion()===epoch)$surveySaveError=(e as Error).message;});},delay);
 }
 function toggleDifficulty(index:number){let list:number[]=$surveyAnswers.difficulties||[];if(list.includes(index))list=list.filter(x=>x!==index);else if(index===6)list=[6];else list=[...list.filter(x=>x!==6),index];setSurvey('difficulties',list);}
 function setSurvey(key:string,value:unknown){$surveyAnswers={...$surveyAnswers,[key]:value};queueSurveySave(key==='details'||typeof value==='string'&&['incident_example','improve_first','missing','other'].includes(key)?300:0);}
 async function finishSurvey(defer=false){
   await flushSurvey();
   if(!defer){try{await api('survey_submit',{answers:$surveyAnswers,revision:surveyRevision});}catch(e){if((e as Error).message===SURVEY_CONFLICT)$surveySaveError=SURVEY_CONFLICT;throw e;}$surveyOffer=false;boot.update(b=>b?{...b,survey:null,survey_due:null}:b);notify('Спасибо за ответы!');}
   navigate('diary',true);
 }
 let loadingDay='';
 function chooseDay(day:string){
   if(gestureSettling&&!gestureCommitting)dayAnimation?.cancel();
   return perform(async()=>{
     if(get(screen)==='review'){
       if(ambiguousGroup)await changeReviewDay(ambiguousGroup,day);
       else{reviewDate=day;await persistReview(true);}
       return;
     }
     if($entry){entryDay=day;return;}
     await loadDiaryDay(day);
   });
 }
 function edgeBack(x:number){
   const ios=telegram?.platform?telegram.platform==='ios':/iPhone|iPad|iPod/.test(navigator.userAgent)||(navigator.platform==='MacIntel'&&navigator.maxTouchPoints>1);
   return ios&&x<=gestureThresholds.edge&&!!($stack.length||$screen==='review'||$screen==='capture'||$settingsSubpage||$hasDialog||(!$rootNav&&$screen!=='welcome'&&!privacyOnly($boot?.access)&&$boot));
 }
 // Cache only recently rendered pages in memory for the interactive back/day preview.
 const motionPages=new Map<string,ScreenPreview>();
 let lastMotionKey='',motionEpoch=-1,gestureSettling=false,gestureCommitting=false,lastMotionTop=0;
 let previewStyles:CSSStyleSheet|undefined;
 function preparePreviewStyles(){
   if(previewStyles)return;
   try{
     const sheet=new CSSStyleSheet();
     const rules=Array.from(document.styleSheets).flatMap(source=>{
       try{return Array.from(source.cssRules,rule=>rule.cssText);}catch{return [];}
     });
     const prefix=`:where(html[data-nutrium-renderer="${rendererId}"]) `;
     // A cached page represents settled content, never a new entrance.
     sheet.replaceSync(rules.join('\n').replaceAll(prefix,'')+
       '\n*,*::before,*::after{animation:none!important;transition:none!important}'+
       '\n:is(main[data-nutrium-day],main[data-nutrium-screen="stats"],main[data-nutrium-screen="report"],nav) button:disabled{opacity:1}');previewStyles=sheet;
   }catch{/* A preview is optional; the real page remains authoritative. */}
 }
 function isolatedPreview(cached:ScreenPreview){
   // A closed shadow root keeps the visual copy out of the application's DOM
   // queries and prevents duplicate IDs, forms, and chart clip paths.
   try{
     if(!previewStyles)preparePreviewStyles();
     if(!previewStyles)return undefined;
     const preview=document.createElement('div');preview.className='gesture-preview';preview.inert=true;preview.setAttribute('aria-hidden','true');
     const shadow=preview.attachShadow({mode:'closed'});shadow.adoptedStyleSheets=[previewStyles];
     // Reuse the already detached visual copy instead of cloning an entire
     // diary again on the first frame of a gesture.
     const node=cached.node;node.style.marginTop=-cached.top+'px';shadow.append(node);
     if(cached.navigation)shadow.append(cached.navigation);
     document.body.append(preview);
     if(cached.scrollLeft.length){
       node.querySelectorAll('[data-nutrium-preview-scroll]').forEach((el,i)=>el.scrollLeft=cached.scrollLeft[i]);
     }
     return preview;
   }catch{return undefined;}
 }
 const motionKey=(page:Screen,subpage='',day='')=>page==='diary'?'diary:'+day:page==='settings'?'settings:'+subpage:page;
 $: visibleMotionKey=$displayScreen==='report'&&$report?'report:detail':motionKey($displayScreen,$settingsPage,$currentDay?.id||'');
 beforeUpdate(()=>{
   const epoch=sessionVersion();
   if(epoch!==motionEpoch){motionPages.clear();lastMotionKey='';motionEpoch=epoch;}
   // The admin panel owns its short-lived nested previews. Never cache a
   // feedback detail or its attachments beyond the lifetime of the panel.
   if(lastMotionKey&&lastMotionKey!==visibleMotionKey&&lastMotionKey!==motionKey('settings','admin')&&lastMotionKey!=='report:detail'){
     const top=lastMotionKey==='report'?reportListTop:lastMotionKey===motionKey('settings')&&$settingsSubpage?settingsTop:lastMotionTop;
     const preview=captureScreen(top,!$rootNav);
     if(preview){
       motionPages.delete(lastMotionKey);motionPages.set(lastMotionKey,preview);
       if(motionPages.size>6)motionPages.delete(motionPages.keys().next().value!);
     }
   }
   lastMotionKey=visibleMotionKey;lastMotionTop=window.scrollY;
 });
 // An uncommitted return can be picked up again. A new swipe on an
 // already committed day always starts from that day's resting position.
 let returning:{node:HTMLElement;arrived:boolean;stop:()=>void}|undefined;
 function gestureStart(id:number,x:number,y:number,target:EventTarget|null,touch:boolean){
   cancelGesture();suppressGestureClick=false;
   const arrived=returning?.arrived;
   if(arrived)returning?.stop();
   if((gestureSettling&&!returning)||$busy||$feedbackBusy||!(target instanceof Element)||target.closest('input,textarea,select,[contenteditable],[data-nutrium-gesture-exclude]'))return;
   const diary=$screen==='diary'&&!$hasDialog&&(!!target.closest('[data-nutrium-surface=screen]')||!!arrived&&!target.closest('nav,button'))&&!target.closest('summary,a,[data-nutrium-swipe-removable]');
   const back=touch&&edgeBack(x);
   if(diary||back)dayGesture={id,x,y,horizontal:false,back,diary,lastX:x,lastTime:performance.now(),velocity:0,width:window.innerWidth};
 }
 function gesturePreview(g:NonNullable<typeof dayGesture>,dx:number){
   if(reducedMotion())return;
   const node=g.node;
   if(!node)return;
   if(dx===0){
     g.preview?.remove();g.preview=undefined;g.previewKey=undefined;
     node.style.translate='';return;
   }
   const key=g.back?($settingsSubpage?motionKey('settings'):$screen==='report'&&$report?'report':motionKey($stack.at(-1)||'diary','',$currentDay?.id||'')):
     motionKey('diary','',(dx>0?$currentDay?.previous:$currentDay?.next)?.id||'');
   const inner=g.back&&$settingsPage==='admin'?$adminPanel?.backPreview():undefined;
   const cached=inner===undefined?motionPages.get(key):inner;
   if(g.previewKey!==key){g.preview?.remove();g.preview=undefined;g.previewKey=key;}
   if(!g.preview&&node.matches('[data-nutrium-surface=screen]')){
     if(cached){g.preview=isolatedPreview(cached);}
     const destination=dx>0?$currentDay?.previous:$currentDay?.next;
     if(!g.preview&&!g.back&&destination){
       // A real date, without invented nutrition or stale diary data.
       const preview=document.createElement('div');preview.className='gesture-preview';preview.inert=true;preview.setAttribute('aria-hidden','true');
       const label=document.createElement('div');label.className='gesture-loading-label';
       const relative=dateLabel(destination.date,$boot?.diary?.date||destination.date);
       label.textContent=/\d/.test(relative)?fullDate(destination.date):relative+'\n'+fullDate(destination.date);
       if(dx>0)label.style.right='0';
       preview.append(label);document.body.append(preview);g.preview=preview;
     }
   }
   const width=g.width;
   if(g.preview){
     // Keep the date centered in the revealed strip, even on a short drag.
     const label=g.preview.firstElementChild as HTMLElement|null;
     if(label){
       label.style.width=Math.abs(dx)+'px';
       label.style.opacity=String(Math.min(1,Math.max(0,(Math.abs(dx)-100)/30)));
     }
     g.preview.style.transform='translateX('+(g.back?(-width+dx)*.25:dx-Math.sign(dx)*width)+'px)';
   }
   node.style.translate=dx+'px 0';
 }
 function dragDistance(g:NonNullable<typeof dayGesture>,dx:number){
   const allowed=g.back?Math.max(0,dx):dx<0&&!$currentDay?.next?dx*.2:dx;
   return Math.max(-g.width,Math.min(g.width,allowed));
 }
 function gestureMove(id:number,x:number,y:number){
   const g=dayGesture;if(!g||g.id!==id)return false;
   let dx=x-g.x+(g.offset||0);const dy=y-g.y;
   const now=performance.now(),elapsed=now-g.lastTime;
   if(elapsed>0){g.velocity=g.velocity*.35+(x-g.lastX)/elapsed*.65;g.lastX=x;g.lastTime=now;}
   if(!g.horizontal&&Math.abs(dy)>gestureThresholds.intent&&Math.abs(dy)>=Math.abs(dx)){cancelGesture();return false;}
   if(!g.horizontal&&Math.abs(dx)>gestureThresholds.intent&&Math.abs(dx)>Math.abs(dy)){
     if(!g.diary&&dx<0){cancelGesture();return false;}
     if(dx<0)g.back=false;
     g.horizontal=true;suppressGestureClick=true;
     g.node=($feedback?document.querySelector<HTMLElement>('[role=dialog][aria-label="Обратная связь"]'):$hasDialog?Array.from(document.querySelectorAll<HTMLElement>('[data-nutrium-surface=sheet]')).filter(node=>!node.closest('[inert]')).at(-1):$screen==='capture'?document.querySelector<HTMLElement>('[data-nutrium-surface=capture]'):document.querySelector<HTMLElement>('[data-nutrium-surface=screen]'))||undefined;
     if(returning){
       if(g.node&&returning.node===g.node){
         const offset=parseFloat(getComputedStyle(g.node).translate)||0;
         g.offset=offset;dx+=offset;
       }
       returning.stop();
     }
     dayAnimation?.cancel();
     if(g.node?.style.pointerEvents==='none'){dayGesture=null;return false;}
     if(g.node){
       for(const animation of g.node.getAnimations()){
         if(animation.effect instanceof KeyframeEffect&&animation.effect.getKeyframes().some(frame=>frame.translate!==undefined))animation.cancel();
       }
       if(!reducedMotion())g.node.classList.add('gesture-moving');
     }
   }
   if(g.horizontal){
     g.distance=dragDistance(g,dx);
     if(!g.frame&&!reducedMotion())g.frame=requestAnimationFrame(()=>{g.frame=undefined;if(dayGesture===g)gesturePreview(g,g.distance||0);});
   }
   return g.horizontal;
 }
 function settleGesture(g:NonNullable<typeof dayGesture>,destination=0,done?:()=>void|Promise<unknown>,arrived=false):Promise<void>{
   if(g.frame){cancelAnimationFrame(g.frame);g.frame=undefined;gesturePreview(g,g.distance||0);}
   const node=g.node,preview=g.preview;
   let animation:Animation|undefined,previewAnimation:Animation|undefined,finished=false;
   gestureSettling=true;
   return new Promise<void>((resolve,reject)=>{
     async function finish(commit:boolean){
       if(finished)return;finished=true;
       try{
         if(commit&&done){
           gestureCommitting=true;
           let result:unknown;
           try{result=done();}finally{gestureCommitting=false;}
           await result;
         }
         if(commit)await tick();
       }catch(error){reject(error);}
       finally{
         animation?.cancel();previewAnimation?.cancel();node?.classList.remove('gesture-moving');if(node)node.style.translate='';preview?.remove();
         returning=undefined;
         if(dayAnimation===animation)dayAnimation=undefined;
         gestureSettling=false;resolve();
       }
     }
     if(!node||reducedMotion()||!g.distance){void finish(true);return;}
     const distance=Math.abs(destination-(g.distance||0));
     const profile=rendererDefinition.motion.settle;
     const fraction=Math.min(1,distance/g.width);
     const duration=Math.round(75+Number(profile.duration)*.85*Math.sqrt(fraction));
     const timing={...profile,duration};
     animation=node.animate([{translate:node.style.translate||'0 0'},{translate:destination+'px 0'}],timing);
     dayAnimation=animation;
     if(!done)returning={node,arrived,stop:()=>{void finish(false);}};
     if(preview)previewAnimation=preview.animate([{transform:preview.style.transform},{transform:'translateX('+(destination?0:g.back?-g.width*.25:-Math.sign(g.distance)*g.width)+'px)'}],timing);
     animation.onfinish=()=>{void finish(true);};
     animation.oncancel=()=>{void finish(false);};
   });
 }
 async function loadDiaryDay(day:string,g?:NonNullable<typeof dayGesture>){
   const epoch=sessionVersion(),origin=get(currentDay);
   const from=motionKey('diary','',origin?.id);
   const top=motionPages.get(motionKey('diary','',day))?.top??0;
   const pending=window.setTimeout(()=>loadingDay='Открываем день…',300);
   let settle:Promise<void>|undefined,arriving=false;
   // A slow connection must never strand the user between two pages.
   const restore=g?window.setTimeout(()=>{settle=settleGesture(g);},100):undefined;
   try{
     const data=await api<Diary>('diary',{day});
     clearTimeout(restore);
     if(settle)await settle;
     checkSession(epoch);
     if(get(screen)!=='diary'||get(currentDay)?.id!==origin?.id||$hasDialog)return;
     clearTimeout(pending);loadingDay='';
     currentDay.set(data);
     await tick();
     window.scrollTo(0,top);
     if(g&&!settle&&g.node&&g.distance&&!reducedMotion()){
       // Hand the gesture to the live destination at the same finger position.
       // Only the departing page is a visual copy, never the incoming values.
       const outgoing=motionPages.get(from);
       g.preview?.remove();
       g.preview=outgoing&&isolatedPreview(outgoing);
       if(g.preview)g.preview.style.transform='translateX('+g.distance+'px)';
       g.distance-=Math.sign(g.distance)*g.width;
       g.node.style.translate=g.distance+'px 0';
       // The request is finished. Do not keep the entire app busy for
       // cosmetic motion or drop a second swipe after the date changes.
       arriving=true;
       void settleGesture(g,0,undefined,true);
     }else if(!reducedMotion()&&data.id!==origin?.id){
       const node=document.querySelector<HTMLElement>('[data-nutrium-day]');
       const direction=origin&&data.start<origin.start?1:-1;
       dayAnimation?.cancel();
       if(node)dayAnimation=animateSurface(node,[{translate:-direction*18+'px 0',opacity:.8},{translate:'0px 0',opacity:1}],{duration:170,easing:'ease-out'});
     }
   }finally{
     clearTimeout(restore);clearTimeout(pending);loadingDay='';
     if(g&&!arriving)await (settle??settleGesture(g));
   }
 }
 function cancelGesture(){const g=dayGesture;dayGesture=null;if(g?.horizontal)settleGesture(g);}
 function gestureEnd(id:number,x:number,y:number){
   const g=dayGesture;
   if(!g||g.id!==id)return false;
   dayGesture=null;
   if(!g.horizontal)return false;
   const dx=x-g.x,dy=y-g.y;
   // The release can cross the origin after the last move event.
   if(g.frame){cancelAnimationFrame(g.frame);g.frame=undefined;}
   g.distance=dragDistance(g,dx+(g.offset||0));
   gesturePreview(g,g.distance);
   const fast=performance.now()-g.lastTime<110&&Math.abs(g.velocity)>.45;
   const reversing=fast&&Math.sign(dx)!==Math.sign(g.velocity);
   const flick=fast&&!reversing&&Math.abs(dx)>=gestureThresholds.flick;
   // A previous return contributes pixels, never intent. Do not commit
   // against a preview still showing the opposite day.
   const aligned=Math.sign(g.distance)===Math.sign(dx);
   if(aligned&&!reversing&&(Math.abs(dx)>=gestureThresholds.commit||flick)&&Math.abs(dx)>Math.abs(dy)&&!$busy){
     if(g.back&&dx>0&&edgeBack(g.x)){
       // Confirmation and overlay dismissal still go through the ordinary Back handler.
       const reviewNeedsConfirmation=$screen==='review'&&!emptyManual($items,$manual,$templateMode,$viewedEntry,$activeDraft,$reviewGroups,$reviewAmounts,$correction,reviewDate);
       const guarded=reviewNeedsConfirmation||$screen==='profile'||$screen==='onboarding'||$screen==='target'||$screen==='survey'||$screen==='capture'||$settingsPage==='meals'||$hasDialog;
       technicalEvent('swipe_back',$screen);settleGesture(g,guarded||!g.preview&&g.node?.matches('[data-nutrium-surface=screen]')?0:g.width,onBack);return true;
     }else if(g.diary&&$screen==='diary'&&!$hasDialog&&$currentDay){
       const day=dx>0?$currentDay.previous:$currentDay.next;
       if(day){technicalEvent('swipe_day',$screen);void perform(()=>loadDiaryDay(day.id,g));return true;}
     }
   }
   settleGesture(g);return true;
 }
 // Touch events avoid implicit pointer capture on buttons in iOS WebViews.
 function touchStart(e:TouchEvent){if(e.touches.length!==1){cancelGesture();return;}const t=e.touches[0];gestureStart(t.identifier,t.clientX,t.clientY,e.target,true);}
 function touchMove(e:TouchEvent){if(e.touches.length!==1){cancelGesture();return;}const t=e.touches[0];if(gestureMove(t.identifier,t.clientX,t.clientY)&&e.cancelable)e.preventDefault();}
 function touchEnd(e:TouchEvent){const t=Array.from(e.changedTouches).find(t=>t.identifier===dayGesture?.id);if(t&&gestureEnd(t.identifier,t.clientX,t.clientY)&&e.cancelable)e.preventDefault();}
 // During arrival the outgoing copy can still cover most of the viewport.
 // Listen on the document for both input types, then capture on the live page
 // only once the gesture has horizontal intent.
 function dayMove(e:PointerEvent){
   if(e.pointerType==='touch'||!gestureMove(e.pointerId,e.clientX,e.clientY))return;
   const node=dayGesture?.node;
   if(node&&!node.hasPointerCapture(e.pointerId))node.setPointerCapture(e.pointerId);
 }
 function dayEnd(e:PointerEvent){if(e.pointerType!=='touch')gestureEnd(e.pointerId,e.clientX,e.clientY);}
 function dayCancel(e:PointerEvent){
   if(e.pointerType==='touch'||e.pointerId!==dayGesture?.id)return;
   if(e.type==='pointercancel'||e.target===dayGesture.node)cancelGesture();
 }
 function gestureClick(e:MouseEvent){if(suppressGestureClick&&e.detail!==0){suppressGestureClick=false;e.preventDefault();e.stopPropagation();}}
 function gesturePointerStart(e:PointerEvent){
   publicTransition?.skipTransition();
   suppressGestureClick=false;
   if(e.pointerType==='touch'){
     if(edgeBack(e.clientX)&&(e.target as Element).closest('[data-nutrium-swipe-removable]'))e.stopPropagation();
   }else if(e.button===0&&e.isPrimary)gestureStart(e.pointerId,e.clientX,e.clientY,e.target,false);
 }
 onMount(()=>{
   document.addEventListener('click',gestureClick,true);
   document.addEventListener('pointerdown',gesturePointerStart,true);
   const rememberScroll=()=>{lastMotionTop=window.scrollY;};window.addEventListener('scroll',rememberScroll,{passive:true});
   return()=>{clearTimeout(prewarm);document.removeEventListener('click',gestureClick,true);document.removeEventListener('pointerdown',gesturePointerStart,true);window.removeEventListener('scroll',rememberScroll);cancelGesture();dayAnimation?.cancel();motionPages.clear();};
 });
 function screenMotion(node:HTMLElement,key:string){
   let animation:Animation|undefined;
   return {update(next:string){
     if(next===key)return;key=next;
     // Keep a running arrival on the persistent surface. Restarting it on
     // each quick step would repeatedly dim and shift the same controls.
     if(animation?.playState==='running')return;
     animation?.cancel();
     if(!gestureSettling&&!gestureCommitting&&!reducedMotion())animation=animateSurface(node,rendererDefinition.motion.navigationFrames,rendererDefinition.motion.navigation);
   },destroy(){animation?.cancel();}};
 }
 function lockCaptureScroll(_node:HTMLElement){
   const root=document.documentElement,body=document.body,top=window.scrollY,origin=captureOrigin;
   const previous={position:body.style.position,top:body.style.top,width:body.style.width,overflow:root.style.overflow};
   root.style.overflow='hidden';body.style.position='fixed';body.style.top=-top+'px';body.style.width='100%';
   return {destroy(){root.style.overflow=previous.overflow;body.style.position=previous.position;body.style.top=previous.top;body.style.width=previous.width;if(get(screen)===origin)window.scrollTo(0,top);}};
 }
 const sheetDismissals=new Map<'capture'|'weight',()=>boolean>();
 let sheetCommit=false;
 function requestSheetDismiss(kind:'capture'|'weight'){
   return !sheetCommit&&!gestureCommitting&&!reducedMotion()&&(sheetDismissals.get(kind)?.()??false);
 }
 function dismissCaptureGesture(node:HTMLElement,kind:'capture'|'weight'='capture'){
   let touch:{id:number;x:number;y:number;dragging:boolean;offset:number;lastY:number;lastTime:number;velocity:number}|null=null;
   let animation:Animation|undefined,closing=false;
   let lastWheel=-Infinity,wheelDistance=0,wheelFromTop=false;
   const atTop=()=>node.scrollTop<=1;
   const available=()=>!$busy&&!closing&&(kind==='weight'?!!($weightDialog||$entry)&&!$confirmation&&!$confirmAction&&!$feedback:!$hasDialog);
   const editable=(target:EventTarget|null)=>target instanceof Element&&!!target.closest('input,textarea,select,[contenteditable]');
   const currentOffset=()=>{const value=getComputedStyle(node).translate;return value&&value!=='none'?value:'0 0';};
   let restoreVeil:(()=>void)|undefined;
   // An interrupted entrance may still contribute a transform (including
   // horizontal centering). Transfer only its vertical travel to the drag.
   function takeOffset(){
     const style=getComputedStyle(node);
     const y=parseFloat(style.translate.split(' ')[1]||'0')||0;
     const entrance=node.getAnimations().find(a=>a.effect instanceof KeyframeEffect&&
       a.effect.getKeyframes().some(frame=>frame.transform!==undefined));
     const remaining=entrance&&style.transform!=='none'?new DOMMatrixReadOnly(style.transform).m42:0;
     entrance?.finish();
     animation?.cancel();
     const offset=Math.max(0,y+remaining);
     node.style.translate=offset?'0 '+offset+'px':'';
     return offset;
   }
   function beginClose(){
     if(closing)return true;
     if(!available())return false;
     const offset=takeOffset();
     touch=null;closing=true;
     const pointerEvents=node.style.pointerEvents;
     node.style.pointerEvents='none';
     const remaining=Math.max(0,window.innerHeight-node.getBoundingClientRect().top);
     const layer=node.closest<HTMLElement>('.overlay,.capture-overlay');
     const scrim=document.querySelector<HTMLElement>('[data-sheet-veil]')??
       (kind==='capture'?layer?.querySelector<HTMLElement>('.capture-backdrop'):layer);
     const profile=rendererDefinition.motion.sheetClose;
     const duration=Math.max(80,Number(profile.duration)*Math.sqrt(remaining/Math.max(1,remaining+offset)));
     const timing={...profile,duration,fill:'forwards' as const};
     const opacity=(el:HTMLElement)=>Number(getComputedStyle(el).opacity);
     if(scrim){
       const from=opacity(scrim);
       scrim.setAttribute('data-sheet-closing','');
       const veil=scrim.animate([{opacity:from},{opacity:0}],timing);
       restoreVeil=()=>{
         veil.cancel();
         // The persistent veil needs its final class before CSS resumes.
         if(scrim.isConnected)getComputedStyle(scrim).opacity;
         scrim.removeAttribute('data-sheet-closing');
         restoreVeil=undefined;
       };
     }
     animation=node.animate([
       {translate:currentOffset(),opacity:opacity(node)},
       {translate:'0 '+(offset+remaining)+'px',opacity:scrim===layer?1:0},
     ],timing);
     animation.onfinish=async()=>{
       closing=false;node.style.pointerEvents=pointerEvents;
       if(available()&&(kind==='weight'||get(screen)==='capture')){
         sheetCommit=true;
         try{onBack();}finally{sheetCommit=false;}
       }
       await tick();
       animation?.cancel();
       node.style.translate='';
       restoreVeil?.();
     };
     return true;
   }
   sheetDismissals.set(kind,beginClose);
   function release(close=false){
     const from=currentOffset();
     touch=null;
     const reduced=reducedMotion();
     if(close&&available()){
       // Keep the existing confirmation flow for unfinished input.
       const dirty=kind==='capture'&&($inputText||$photos.length||audio||$recording||$transcribing||$activeDraft?.processing);
       if(!reduced&&!dirty&&beginClose())return;
       sheetCommit=true;
       try{onBack();}finally{sheetCommit=false;}
     }
     animation?.cancel();node.style.translate='';
     if(!reduced&&from!=='0 0'){
       const profile=rendererDefinition.motion.sheetReturn;
       const travel=Math.abs(parseFloat(from.split(' ')[1])||0);
       const duration=Number(profile.duration)*Math.min(1,.5+travel/160);
       animation=node.animate([{translate:from},{translate:'0 0'}],{...profile,duration});
     }
   }
   function start(e:TouchEvent){
     if(e.touches.length!==1||!atTop()||!available()||editable(e.target)){if(touch)release();return;}
     // Leave a returning panel alone until the new touch has drag intent.
     // Tapping a control during the return must still activate it.
     const t=e.touches[0];touch={id:t.identifier,x:t.clientX,y:t.clientY,dragging:false,offset:0,lastY:t.clientY,lastTime:performance.now(),velocity:0};
   }
   function move(e:TouchEvent){
     if(!touch)return;
     if(e.touches.length!==1||!available()){release();return;}
     const t=e.touches[0],dx=t.clientX-touch.x,dy=t.clientY-touch.y;
     if(t.identifier!==touch.id){release();return;}
     const now=performance.now(),elapsed=now-touch.lastTime;
     if(elapsed>0){touch.velocity=touch.velocity*.35+(t.clientY-touch.lastY)/elapsed*.65;touch.lastY=t.clientY;touch.lastTime=now;}
     if(!touch.dragging){
       if(dy<-5||Math.abs(dx)>Math.max(8,dy)||!atTop()){touch=null;return;}
       if(dy<=5)return;
       if(!e.cancelable){touch=null;return;}
       touch.offset=takeOffset();touch.dragging=true;suppressGestureClick=true;
     }
     if(e.cancelable)e.preventDefault();
     const distance=Math.max(0,dy+touch.offset);
     if(!reducedMotion())node.style.translate='0 '+Math.min(distance,node.offsetHeight)+'px';
   }
   function end(e:TouchEvent){
     if(!touch)return;
     const last=Array.from(e.changedTouches).find(t=>t.identifier===touch?.id);
     if(!last)return;
     if(!touch.dragging){touch=null;return;}
     if(e.cancelable)e.preventDefault();
     // Only the user's travel counts, never the unfinished entrance.
     const travel=last.clientY-touch.y;
     const flick=performance.now()-touch.lastTime<110&&touch.velocity>.5&&travel>=gestureThresholds.flick;
     release(travel>=gestureThresholds.sheetCommit||flick);
   }
   function cancel(){if(touch)release();}
   function wheel(e:WheelEvent){
     if(e.ctrlKey||editable(e.target)||!available())return;
     if(e.timeStamp-lastWheel>180){wheelDistance=0;wheelFromTop=atTop()&&e.deltaY<0;}
     lastWheel=e.timeStamp;
     if(e.deltaY>=0||Math.abs(e.deltaX)>=Math.abs(e.deltaY)||!atTop()){wheelFromTop=false;return;}
     if(!wheelFromTop)return;
     e.preventDefault();
     wheelDistance+=-e.deltaY*(e.deltaMode===1?16:e.deltaMode===2?node.clientHeight:1);
     if(wheelDistance>=gestureThresholds.sheetCommit){wheelFromTop=false;release(true);}
   }
   node.addEventListener('touchstart',start,{passive:true});
   node.addEventListener('touchmove',move,{passive:false});
   node.addEventListener('touchend',end,{passive:false});
   node.addEventListener('touchcancel',cancel);
   node.addEventListener('wheel',wheel,{passive:false});
   return {destroy(){
     if(sheetDismissals.get(kind)===beginClose)sheetDismissals.delete(kind);
     animation?.cancel();
     if(closing)restoreVeil?.();
     node.removeEventListener('touchstart',start);
     node.removeEventListener('touchmove',move);
     node.removeEventListener('touchend',end);
     node.removeEventListener('touchcancel',cancel);
     node.removeEventListener('wheel',wheel);
   }};
 }
 function dismissKeyboard(e:MouseEvent){const target=e.target as HTMLElement;if($expenditureHelp&&!target.closest('[data-nutrium-info]'))$expenditureHelp=false;const active=document.activeElement;if(active instanceof HTMLElement&&active.matches('input,textarea')&&!target.closest('input,textarea,select,[contenteditable]')){active.blur();try{if(telegram?.isVersionAtLeast?.('9.1'))telegram.hideKeyboard?.();}catch{}}}

 function askClearDiary(){$confirmAction={title:'Очистить дневник?',label:'Очистить',destructive:true,description:'Будут удалены записи еды и веса, незавершённые операции, история наблюдений и отчётов. Профиль, рост, настройки, блюда и доступ сохранятся. Nutrium может пересчитать автоматические цели питания.',run:async()=>{await api('clear',{confirm:true});const b=await refresh();await loadFoodRecovery(b,null);navigate('diary',true);}};}

 function askDeleteAccount(){$confirmAction={title:'Удалить аккаунт?',label:'Удалить',destructive:true,description:'Все данные аккаунта в Nutrium будут удалены. Это действие нельзя отменить.',run:async()=>{const key=draftStorageKey();await api('delete_account',{confirm:true});await clearFoodDraft(key);boot.set(null);currentDay.set(null);activeDraft.set(null);screen.set('error');$accountDeleted=true;}};}

 function answerHeightReview(answer:'unchanged'|'skip'){return perform(async()=>{await api('height_review',{answer});await refresh($currentDay?.id);});}
 async function answerCompleteness(status:'complete'|'incomplete'){
   const day=$currentDay,prompt=$completeness;
   if(!day||day.id!==day.today||prompt?.id!==day.previous.id||day.previous.status!==null)return;
   return perform(async()=>{await api('day_status',{day:prompt.id,status});motionPages.clear();await refresh(day.id);});
 }
 async function changeDayStatus(status:string|null){
   const day=$currentDay;
   if(!day?.closed||!$boot?.personal_available||day.status===status)return;
   return perform(async()=>{await api('day_status',{day:day.id,status});motionPages.clear();await refresh(day.id);});
 }
 function deferSurvey(){return perform(()=>finishSurvey(true));}
 function openAccess(){return perform(async()=>{await refresh($currentDay?.id);loadSettings();openSettingsPage('access');});}
 function openDiary(){return perform(async()=>{await refresh($currentDay?.id,true);offers=await api('offers');navigate('diary',true);});}
 function cancelConfirmation(){return perform(async()=>{await api('draft_cancel',{id:$confirmation!.id,version:$confirmation!.version});$confirmation=null;});}
 function confirmPendingAction(){return perform(async()=>{const action=$confirmAction;await action!.run();if($confirmAction===action)$confirmAction=null;});}
 function cancelPendingAction(){$confirmAction=null;failure.set('');}
 function closeApp(){telegram?.close();}
 function reportError(message:string){technicalEvent('media',$screen);failure.set(message);}
 function openWeight(){
   if(!$boot?.can_weigh||!$currentDay)return;
   const measurement=$currentDay.entries.find(e=>e.kind==='weight');
   if(measurement){
     $entry=measurement;
     entryDay='';
     $entryWeight=String(measurement.data.value).replace('.',',');
   }else{$entryWeight='';$weightDialog=true;}
 }
 function submitWeight(){return perform(async()=>{await logWeight();$weightDialog=false;});}
 function submitWeightEdit(){return perform(async()=>{await logWeight($entry!);$entry=null;});}
 function openManualEntry(){if($inputText.trim()||$photos.length)askSettingsConfirm('Перейти к ручному вводу?','Введённое описание и фотографии будут удалены.','Продолжить',()=>{startManual();});else startManual();}
 function askDiscardRecovery(){askSettingsConfirm('Удалить черновик?','Незавершённая запись будет удалена.','Удалить',discardRecovery);}
 function askCombineReview(){$confirmAction={title:'Объединить блюда?',description:'Будет создано одно блюдо с общей пищевой ценностью.',run:combineReview};}
 function askDeleteSavedMeal(){const selected=$editingMeal!;$confirmAction={title:'Удалить блюдо?',destructive:true,description:'Записи в дневнике останутся.',run:()=>deleteSavedMeal(selected)};}
 function askDeleteEntry(){const selected=$viewedEntry!;$confirmAction={title:'Удалить запись?',label:'Удалить',destructive:true,description:'Эта запись будет удалена из дневника.',run:()=>deleteEntry(selected)};}
 function changeWeightGap(enabled:boolean){return perform(()=>settings({weight_gap:enabled}));}
 function saveMealLayout(enabled:boolean){return perform(()=>settings({meal_grouped:enabled}));}
 async function saveMealSettings(value:MealPlan){await settings({meal_plan:value});await tick();$mealSettings?.saved();}
 function startOnboarding(){$step=validZone($profile.zone)?0:12;zoneReturn=0;navigate('onboarding');}

 // The host and all stores above stay mounted across renderer changes.
 const neutralDefinition:RendererDefinition={component:Neutral,chrome:neutralChrome,motion:neutralMotion};
 let rendererDefinition=neutralDefinition;
 let rendererId:RendererId='neutral';
 // Once per renderer, off the first paint. No background polling while idle.
 let prewarm:number|undefined;
 $: if(!$initializing&&rendererId){
   clearTimeout(prewarm);
   prewarm=window.setTimeout(preparePreviewStyles,100);
 }
 $: syncNativeChrome($initializing||$initializationError?startupChrome:rendererDefinition.chrome);
 const registry:RendererRegistry={neutral:async()=>neutralDefinition};
 const entries=import.meta.glob<{default:RendererDefinition}>('../presentations/{A,B,C,D}/entry.ts');
 for(const id of designIds){const load=entries[`../presentations/${id}/entry.ts`];if(load)registry[id]=()=>load().then(module=>module.default);}
 // The proof and test hook are compiled out of ordinary production builds.
 if(import.meta.env.MODE==='test')registry.proof=()=>import('../presentations/proof/entry').then(module=>module.default);
 let startingAppearance=false,publicAppearanceSwitch=false,publicTransition:ViewTransition|undefined;
 const useAssignedAppearance=()=>import.meta.env.MODE!=='test'&&!import.meta.env.DEV||
   new URLSearchParams(location.search).get('renderer')==='assigned';
 const canSwitch=()=>startingAppearance||!get(busy)&&!get(recording)&&!get(transcribing)&&!get(cameraOpen)&&!get(feedbackBusy)&&!get(mealSettingsDirty)&&get(settingsPage)!=='meals'&&!get(recognitionWaiting)&&!get(recognitionInterrupted)&&!get(activeDraft)?.processing&&!gestureSettling&&!dayGesture;
 const appearanceHost=createAppearanceHost(registry,canSwitch,async(id,definition,activate)=>{
   const top=window.scrollY;
   const focus=document.activeElement instanceof HTMLElement?document.activeElement.dataset.nutriumFocus:undefined;
   const anchor=document.querySelector<HTMLElement>('[data-nutrium-appearance]');
   const anchorTop=anchor?.getBoundingClientRect().top;
   let applied=false;
   const update=async()=>{
     if(applied||!activate())return;
     applied=true;
     cancelGesture();dayAnimation?.cancel();motionPages.clear();previewStyles=undefined;lastMotionKey='';
     rendererId=id;document.documentElement.dataset.nutriumRenderer=id;rendererDefinition=definition;
     syncNativeChrome($initializing||$initializationError?startupChrome:definition.chrome);
     await tick();
     const next=document.querySelector<HTMLElement>('[data-nutrium-appearance]');
     window.scrollTo(0,anchorTop!==undefined&&next?window.scrollY+next.getBoundingClientRect().top-anchorTop:top);
     if(focus)document.querySelector<HTMLElement>(`[data-nutrium-focus="${CSS.escape(focus)}"]`)?.focus({preventScroll:true});
   };
   const animated=publicAppearanceSwitch&&!reducedMotion();
   const lowPerformance=telegramDeviceDetails(telegram?.platform,navigator.userAgent).performance_class==='LOW';
   if(animated&&!lowPerformance&&typeof document.startViewTransition==='function'){
     try{
       const transition=document.startViewTransition(update);publicTransition=transition;
       await transition.updateCallbackDone;await transition.finished.catch(()=>{});
     }catch{await update();}finally{publicTransition=undefined;}
   }else{
     await update();
     if(animated)document.querySelector<HTMLElement>('#app')?.animate([{opacity:.84,transform:'scale(.995)'},{opacity:1,transform:'none'}],{duration:220,easing:'ease-out'});
   }
 });
 const canSelectAppearance=()=>get(screen)==='settings'&&!get(settingsPage)&&!get(hasDialog);
 async function selectAppearance(id:DesignId):Promise<SwitchResult>{
   if(publicAppearanceSwitch||!canSelectAppearance()||!canSwitch())return 'blocked';
   publicAppearanceSwitch=true;
   try{
     const result=await appearanceHost.switchTo(id,canSelectAppearance);
     if(result==='failed'||result==='unavailable')notify('Не удалось загрузить оформление. Повторите попытку.',true);
     if(result!=='switched'&&result!=='unchanged')return result;
     if(result==='switched')technicalEvent('appearance',get(screen));
     if(get(boot)?.design!==id){
       const saved=await perform(async()=>await api<{design:DesignId}>('appearance',{design:id}));
       if(saved)boot.update(value=>value?{...value,design:saved.design,settings:{...value.settings,appearance:saved.design}}:value);
       else notify('Не удалось подтвердить сохранение оформления. Повторите выбор.',true);
     }
     return result;
   }finally{publicAppearanceSwitch=false;}
 }
 const appearance={state:appearanceHost.state,select:selectAppearance};
 if(import.meta.env.DEV||import.meta.env.MODE==='test')onMount(()=>{
   const testWindow=window as Window&{__nutriumRendererTest?:typeof appearanceHost.switchTo};
   testWindow.__nutriumRendererTest=appearanceHost.switchTo;
   return()=>{delete testWindow.__nutriumRendererTest;appearanceHost.invalidate();};
 });
 const runtime:RendererRuntime={
  appearance,
  state:{
    accountDeleted: readonly(accountDeleted),
    adminPanel,
    ageSetup: readonly(ageSetup),
    backdropPressed: backdropPressed,
    boundary: readonly(boundary),
    boundaryRevision: readonly(boundaryRevision),
    cameraOpen: cameraOpen,
    captureDay: readonly(captureDay),
    captureFoodTab: captureFoodTab,
    capturePanel: capturePanel,
    captureSearch: captureSearch,
    collapsedMeals: readonly(collapsedMeals),
    completeness: completeness,
    confirmAction: readonly(confirmAction),
    confirmation: readonly(confirmation),
    correction: correction,
    destinationLoading: readonly(destinationLoading),
    displayScreen: readonly(displayScreen),
    duplicateMeal: duplicateMeal,
    editProfile: readonly(editProfile),
    editingMeal: readonly(editingMeal),
    energy: readonly(energy),
    entry: entry,
    entryWeight: entryWeight,
    expenditureHelp: expenditureHelp,
    feedback: feedback,
    feedbackDiagnostics: readonly(feedbackDiagnostics),
    includeFeedbackDiagnostics,
    feedbackBusy: readonly(feedbackBusy),
    feedbackError: readonly(feedbackError),
    feedbackImages: readonly(feedbackImages),
    feedbackPosition: readonly(feedbackPosition),
    feedbackText: feedbackText,
    galleryInput: galleryInput,
    hasDialog: readonly(hasDialog),
    historyLoading: readonly(historyLoading),
    historyFailed: readonly(historyFailed),
    historyOffsets,
    initializationError: readonly(initializationError),
    initializing: readonly(initializing),
    inputText: inputText,
    invalidAmounts: readonly(invalidAmounts),
    items: readonly(items),
    keyboardInset: keyboardInset,
    manual: readonly(manual),
    mealChanged: readonly(mealChanged),
    mealDay: readonly(mealDay),
    mealEditor: readonly(mealEditor),
    mealOverride: mealOverride,
    mealPlan: readonly(mealPlan),
    mealSettings: mealSettings,
    mealSettingsDirty: mealSettingsDirty,
    mealSettingsTitle: mealSettingsTitle,
    meals: readonly(meals),
    offerBanner: readonly(offerBanner),
    originalFood: readonly(originalFood),
    pausedRecognition: readonly(pausedRecognition),
    photoMenu: photoMenu,
    photos: readonly(photos),
    pilotIntro: pilotIntro,
    pins: readonly(pins),
    pinsDirty: readonly(pinsDirty),
    portionAmount: portionAmount,
    portionDraft: readonly(portionDraft),
    portionFood: readonly(portionFood),
    preferenceReview: preferenceReview,
    preferences: preferences,
    preview: readonly(preview),
    profile: profile,
    profileEditTitle: readonly(profileEditTitle),
    readyCount: readonly(readyCount),
    recentFoods: readonly(recentFoods),
    recentHistory: readonly(recentHistory),
    recording: recording,
    recoveryGroups: readonly(recoveryGroups),
    recoveryLocal: readonly(recoveryLocal),
    replaceWeight: replaceWeight,
    report: readonly(report),
    reportPeriod: readonly(reportPeriod),
    reportPreview: readonly(reportPreview),
    reportStatus: readonly(reportStatus),
    reportTime: readonly(reportTime),
    reportWeekday: readonly(reportWeekday),
    reports: readonly(reports),
    retryProposal: readonly(retryProposal),
    retrySourceId: readonly(retrySourceId),
    reviewAmounts: reviewAmounts,
    reviewEdit: readonly(reviewEdit),
    reviewFoods: readonly(reviewFoods),
    reviewGroups: readonly(reviewGroups),
    reviewLoading: readonly(reviewLoading),
    reviewTotals: readonly(reviewTotals),
    rootNav: readonly(rootNav),
    search: search,
    selection: readonly(selection),
    settingsPage: readonly(settingsPage),
    settingsSubpage: readonly(settingsSubpage),
    setupLegal: setupLegal,
    showUpdate: readonly(showUpdate),
    step: step,
    submittedSource: readonly(submittedSource),
    surveyAnswers: readonly(surveyAnswers),
    surveyOffer: readonly(surveyOffer),
    surveySaveError: readonly(surveySaveError),
    surveySaveTask: readonly(surveySaveTask),
    targetEditor: targetEditor,
    targetEditorValid: readonly(targetEditorValid),
    templateMode: readonly(templateMode),
    toast: toast,
    toastError: readonly(toastError),
    transcribing: transcribing,
    valueEditor: readonly(valueEditor),
    valueIndex: readonly(valueIndex),
    viewedEntry: readonly(viewedEntry),
    visibleBottom: readonly(visibleBottom),
    voiceControl: voiceControl,
    weightCurrent: weightCurrent,
    weightDays: readonly(weightDays),
    weightDialog: weightDialog,
    weightEnabled: readonly(weightEnabled),
    weightGap: readonly(weightGap),
    weightTime: readonly(weightTime),
    zone: readonly(zone),
    activeDraft: readonly(activeDraft),
    ambiguous: readonly(ambiguous),
    boot: readonly(boot),
    busy: readonly(busy),
    connectionWaiting: readonly(connectionWaiting),
    currentDay: readonly(currentDay),
    failure: readonly(failure),
    recognitionInterrupted: readonly(recognitionInterrupted),
    recognitionWaiting: readonly(recognitionWaiting),
    screen: readonly(screen),
    stack: readonly(stack)
  },
  actions:{
    acceptValue, addFeedbackImages, addPhotos, ageReview, answerCompleteness, answerHeightReview, answerOffer, applyTargetEditor, askCancel, askClearDiary, askCombineReview, askDeleteAccount, askDeleteEntry, askDeleteSavedMeal, askDiscardRecovery, askSettingsConfirm, cancelConfirmation, cancelPendingAction, changeBoundary, changeDayStatus, changeNotification, changeNotificationTime, changeReviewDay, changeWeightDay, changeWeightGap, changeWeightRecording, chooseDay, choosePhoto, clockParts, closeApp, confirmDraft, confirmFood, confirmPendingAction, createReport, createSavedMeal, deferSurvey, discardPausedRecognition, dismissCaptureGesture, dismissOffer, dismissUpdate, openReleaseReport, displayReviewFood, doEntry, editField, editMissing, editReviewAnswer, editSavedMeal, editValue, editableItems, entryChanged, excludeGroup, excludeValue, exportData, finishProfile, finishSurvey, flushSurvey, foodTotal, groupName, init, loadSettings, lockCaptureScroll, logMeal, makePreview, navigate, onBack, openAccess, openAdmin, openCapture, openDiary, openEntry, openGoalField, openManualEntry, openMealPortion, openMeals, openPhotoMenu, openProfile, openProposal, openRecentFood, openReport, openSettings, openSettingsPage, openStats, openTarget, openTargetEditor, openWeight, perform, readyGroup, recognize, removeFeedbackImage, removePhoto, replaceItem, reportError, reportRange, restoreFailedCapture, resumeFoodRecovery, retryRecognition, revealSelectedMeal, reviewAmountKey, saveEditedMeal, saveMeal, saveMealLayout, saveMealSettings, saveStep, screenMotion, movableFeedback, sendFeedback, setSurvey, showFeedback, showReport, startOnboarding, stopRecognitionWaiting, submitWeight, submitWeightEdit, targetPreview, toggleDifficulty, toggleMeal, validItems
  }
 };
</script>
<svelte:document on:click={dismissKeyboard}
    on:touchstart|capture={touchStart} on:touchmove|capture|nonpassive={touchMove}
    on:touchend|capture|nonpassive={touchEnd} on:touchcancel|capture={cancelGesture}
    on:pointermove|capture={dayMove} on:pointerup|capture={dayEnd}
    on:pointercancel|capture={dayCancel} on:lostpointercapture|capture={dayCancel}
    on:pointerdown={e=>{if(!(e.target as HTMLElement).closest("[data-nutrium-capture-backdrop]"))$backdropPressed=false;}}/>
 {#if $initializing||$initializationError}
   <Startup loading={$initializing} error={$initializationError} retry={init}/>
 {:else}
   <svelte:component this={rendererDefinition.component} {runtime}/>
   {#if loadingDay&&$screen==='diary'}<div class="day-loading" role="status">{loadingDay}</div>{/if}
 {/if}
 {#if dateChoice}<DatePicker choice={dateChoice} dismiss={dismissDatePicker}/>{/if}
