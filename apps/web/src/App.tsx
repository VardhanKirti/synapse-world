import { lazy, Suspense, useEffect, useState } from 'react';
import { InterventionPanel, TelemetryPanel } from './WorldDataTools';
import { BrandMark } from './BrandMark';
import { VisitorCount } from './VisitorCount';
import { Icon, tactile } from './Workbench';
import { QueryClient, QueryClientProvider, useQuery } from '@tanstack/react-query';
import { api, researchApi, timelineApi, type MetricsOut } from './api';
import { useWorldStore } from './store';
import { useWorldStream } from './useWorldStream';
import { saveWorldCache } from './worldCache';
import { WorldPreview } from './WorldPreview';
const WorldScene3D = lazy(() => import('./world3d/WorldRenderer').then(m => ({ default: m.WorldScene3D })));
import { useViewStore } from './world3d/viewStore';
const IntelligenceStudio = lazy(() => import('./IntelligenceStudio').then(m => ({ default: m.IntelligenceStudio })));
const ExperimentStudio = lazy(() => import('./ExperimentStudio').then(m => ({ default: m.ExperimentStudio })));
import { SocialPanel, LifeSection, ClockChip } from './SocialPanel';
import { CivilizationPanel, CitizenAmbitions, eventPosition, focusTile } from './CivilizationPanel';
import { PlaybackControls, TimelineControls } from './WorldControls';
const client=new QueryClient();
const num=(n:number|undefined)=>n===undefined?'—':n.toLocaleString();
function Meter({label,value}:{label:string;value:number}){return <><div className="metric-label"><span>{label}</span><span>{Math.round(value/10)}%</span></div><div className="meter"><i style={{width:`${Math.max(0,Math.min(100,value/10))}%`}}/></div></>}
function Console(){
 const [playing,setPlaying]=useState(false);
 const [returnTo,setReturnTo]=useState<"Civilization"|"Social"|null>(null);
 const [pinning,setPinning]=useState(false);
 const [journalQuery,setJournalQuery]=useState('');
 const [dock,setDock]=useState<string|null>(null);
 useEffect(() => {
   if (dock) document.querySelector('.command-dock')?.scrollIntoView({block: 'start'});
 }, [dock]);
 const [intelligenceSection,setIntelligenceSection]=useState<import('./IntelligenceStudio').IntelligenceSection>('overview');
 const [navigationRequest,setNavigationRequest]=useState(0),[visitedIntelligence,setVisitedIntelligence]=useState(false),[visitedExperiments,setVisitedExperiments]=useState(false);
 const [checkpointLabel,setCheckpointLabel]=useState("");
 const [checkpointTick,setCheckpointTick]=useState(-1); const [preview,setPreview]=useState(false);
 const [worldId,setWorldId]=useState<string|null>(()=>sessionStorage.getItem("synapse-world-id") || import.meta.env.VITE_WORLD_ID || null),[view,setView]=useState('World'),[busy,setBusy]=useState(false),[error,setError]=useState(''),[filter,setFilter]=useState(''),[history,setHistory]=useState<MetricsOut[]>([]),[notice,setNotice]=useState('');
 useEffect(()=>{
  if(worldId){
    sessionStorage.setItem("synapse-world-id",worldId);
    const ids=JSON.parse(sessionStorage.getItem("synapse-world-history")??"[]") as string[];
    sessionStorage.setItem("synapse-world-history",JSON.stringify([worldId,...ids.filter(id=>id!==worldId)].slice(0,30)));
  }
 },[worldId]); useWorldStream(worldId);const store=useWorldStore();const {citizens,settlements,selectedCitizenId,tick,connectionStatus,events}=store;
 useEffect(()=>{const v=useViewStore.getState();if(view==="World"&&selectedCitizenId!==null&&v.cameraMode!=="follow")setDock("Citizen")},[selectedCitizenId]);
 const world=useQuery({queryKey:['world',worldId],queryFn:()=>api.getWorld(worldId!),enabled:!!worldId,refetchInterval:15000});
 const metrics=useQuery({queryKey:['metrics',worldId],queryFn:()=>api.getMetrics(worldId!),enabled:!!worldId&&view==='World',refetchInterval:view==='World'?5000:false});
 const state=useQuery({queryKey:['state',worldId],queryFn:()=>researchApi.state(worldId!),enabled:!!worldId&&view!=='Experiments',refetchInterval:view!=='Experiments'?5000:false});
 useEffect(()=>{const current=useWorldStore.getState();if(worldId&&current.worldId===worldId&&state.data){const d=state.data;saveWorldCache(worldId,d);if(d.tick>=current.tick)current.applySnapshot(d.tick,d.map,d.citizens,d.settlements,d)}},[state.data,worldId]);
 const historical=useQuery({queryKey:["checkpoint",worldId,checkpointTick],queryFn:()=>timelineApi.checkpoint(worldId!,checkpointTick),enabled:!!worldId&&checkpointTick>=0&&preview});
 const checkpoints=useQuery({queryKey:["checkpoints",worldId],queryFn:()=>timelineApi.checkpoints(worldId!),enabled:!!worldId&&(dock==="Timeline"||preview||playing),refetchInterval:(dock==="Timeline"||preview||playing)?10000:false});
 const labels=useQuery({queryKey:["checkpoint-labels",worldId],queryFn:()=>timelineApi.labels(worldId!),enabled:!!worldId&&dock==="Timeline",refetchInterval:dock==="Timeline"?10000:false});
 useEffect(()=>{if(metrics.data)setHistory(h=>h.at(-1)?.tick===metrics.data!.tick?h:[...h,metrics.data!].slice(-80))},[metrics.data]);
 const fork=async()=>{if(!worldId||checkpointTick<0)return;setBusy(true);try{const branch=await timelineApi.branch(worldId,checkpointTick);await researchApi.pause(worldId,true);useWorldStore.getState().setWorldId(branch.id);setHistory([]);setWorldId(branch.id);setPlaying(false);setCheckpointTick(-1);setPreview(false);setNotice("Branch created from saved checkpoint");return true}catch(e){setError(String(e));return false}finally{setBusy(false)}};
 useEffect(()=>{
  if(!playing || !checkpoints.data?.length)return;
  const timer=window.setInterval(()=>setCheckpointTick(current=>{
   const ticks=checkpoints.data!; const next=ticks.find(t=>t>current);
   if(next===undefined){setPlaying(false);return current}return next;
  }),1200);return()=>window.clearInterval(timer);
 },[playing,checkpoints.data]);
 const changeSpeed=async(speed:number)=>{if(worldId)try{await researchApi.speed(worldId,speed);await world.refetch()}catch(e){setError(String(e))}};
 const pause=async()=>{if(!worldId)return;try{await researchApi.pause(worldId,world.data?.status!=='paused');await world.refetch()}catch(e){setError(String(e))}};
 const live=worldId?Object.values(citizens):[];const selected=citizens[selectedCitizenId??-1]??state.data?.citizens.find(c=>c.id===selectedCitizenId);const m=metrics.data;
 const matchingAgents=live.filter(c => (c.name+' '+c.role).toLowerCase().includes(filter.trim().toLowerCase()));
 const journalEntries=events.slice(-30).reverse().filter(e => {
   const citizen=typeof e.payload.citizen_id==='number' ? citizens[e.payload.citizen_id] : undefined;
   return [e.kind.replaceAll('_',' '),e.tick,e.payload.citizen_id,citizen?.name].join(' ').toLowerCase().includes(journalQuery.trim().toLowerCase());
 });
 function openCitizen(id:number,source:"Civilization"|"Social") {
   setReturnTo(source); store.selectCitizen(id); setDock("Citizen");
 }
 const navigate=(next:string)=>{if(next!==view){tactile();setView(next);if(next==="Intelligence")setVisitedIntelligence(true);if(next==="Experiments")setVisitedExperiments(true)}};
 const navigation=[["World","World","world"],["Intelligence","Intelligence","network"],["Experiments","Experimentation","flask"]] as const;
 useEffect(()=>{
   const listener=(e:KeyboardEvent)=>{
     if(e.target instanceof HTMLElement&&(/INPUT|TEXTAREA|SELECT/.test(e.target.tagName)||e.target.isContentEditable))return;
     if(e.key==="Escape"&&view==="World"){setDock(null);return}
     if(e.altKey&&["1","2","3"].includes(e.key)){
       e.preventDefault();
       const next=navigation[Number(e.key)-1][0];
       if(next!==view){tactile();setView(next);if(next==="Intelligence")setVisitedIntelligence(true);if(next==="Experiments")setVisitedExperiments(true)}
     }
   };
   window.addEventListener("keydown",listener);return()=>window.removeEventListener("keydown",listener);
 },[view]);
 return <div className="shell"><header className="top product-top">
   <button className="brand product-brand" onClick={()=>navigate("World")} aria-label="Synapse World home"><BrandMark className="product-mark"/><span><strong>Synapse<span>World</span></strong><small>Civilization research laboratory</small></span></button>
   <nav className="nav product-nav" aria-label="Main navigation">{navigation.map(([id,label,icon],index)=><button key={id} aria-keyshortcuts={`Alt+${index+1}`} title={`${label} · Alt+${index+1}`} aria-current={view===id?"page":undefined} className={view===id?"active":""} onClick={()=>navigate(id)}><Icon name={icon} size={17}/><span>{label}</span></button>)}</nav>
   <div className="product-end"><div className="product-status" role="status"><i className={worldId&&connectionStatus==="open"&&world.data?.status!=="paused"?"live":""}/><span>{worldId?(connectionStatus==="open"?(world.data?.status==="paused"?"Paused":"Live civilization"):store.previewSavedAt!==null?"Saved checkpoint · Connecting live":store.map?"Last available world · Reconnecting":"Connecting to world"):"Ready"}</span></div><VisitorCount/></div>
 </header>
 {error&&<p className="error">{error}</p>}
 <main className="world-stage" hidden={view!=="World"}>
  {worldId?<Suspense fallback={<WorldPreview/>}><WorldScene3D visible={view==="World"} historical={preview?historical.data:undefined}/></Suspense>:<div className="world-launch"><h2>World offline</h2><p>The live view will be available when a world is connected.</p></div>}
  {worldId&&<div className="world-hud"><div><div className="eyebrow">{preview?'Historical checkpoint':worldId?'Expedition in progress':'World laboratory'}</div><h2>{preview?`Tick ${checkpointTick}`:'World overview'}</h2><span className="muted">{worldId?`Seed ${world.data?.seed??'...'} · ${settlements.length} settlements`:'Choose your initial conditions'}</span></div>{worldId&&<ClockChip tick={tick}/>}{worldId&&<div className="world-ticker"><span><b>{num(m?.alive)}</b> citizens</span><span><b>{m?.avg_health_pct??'—'}%</b> vitality</span><span><b>{tick}</b> tick</span><PlaybackControls paused={world.data?.status==="paused"} speed={world.data?.speed??1} onPause={pause} onSpeed={changeSpeed}/></div>}</div>}
  {worldId&&<div className="command-dock" role="navigation" aria-label="World tools">{[['Environment','⚡','Intervene'],['Citizen','◎','Agents'],['Social','✉','Social'],['Civilization','▣','Civic'],['Timeline','◷','Timeline'],['Telemetry','▥','Telemetry'],['Journal','≡','Journal']].map(([id,icon,label])=><button key={id} aria-expanded={dock===id} aria-controls={dock===id?"world-tool-panel":undefined} className={dock===id?'active':''} disabled={!worldId} onClick={()=>{setReturnTo(null);setDock(d=>d===id?null:id)}}><span>{icon}</span>{label}</button>)}</div>}
  {dock&&<section className="command-sheet" id="world-tool-panel" aria-label={`${dock} workspace`}><div className="sheet-grip"/><div className="sheet-head"><div><div className="eyebrow">Civilization workspace</div><h2>{dock==='Environment'?'Alter the environment':dock==='Citizen'?'Citizen dossier':dock==='Social'?'Social life & town watch':dock==='Timeline'?'Timeline & checkpoints':dock==='Telemetry'?'Civilization telemetry':dock==='Civilization'?'Economy & governance':'Expedition journal'}</h2></div><button onClick={()=>setDock(null)} className="close-sheet" aria-label="Close workspace">×</button></div>
   {dock==="Environment"&&worldId&&<InterventionPanel worldId={worldId}/>}
   {dock==="Citizen"&&returnTo&&<button className="return-tool" onClick={()=>{setDock(returnTo);setReturnTo(null)}}>← Back to {returnTo==="Civilization"?"Civic":"Social"}</button>}

   {dock==='Citizen'&&<div className="dossier"><div><label className="directory-label" htmlFor="agent-search">Citizen directory <small>{matchingAgents.length} matches</small></label><input id="agent-search" className="filter" placeholder="Search by name or role" value={filter} onChange={e=>setFilter(e.target.value)}/><div className="agent-list">{!matchingAgents.length&&<p>No citizens match this search.</p>}{matchingAgents.map(c=><button key={c.id} className={selectedCitizenId===c.id?'active':''} onClick={()=>store.selectCitizen(c.id)}><span>{c.name}</span><span>{c.role}</span></button>)}</div></div>{selected?<><div><div className="eyebrow">Agent {String(selected.id).padStart(3,'0')} · {selected.role}</div><div className="agent-name">{selected.name}</div><Meter label="Vitality" value={selected.health}/><Meter label="Energy" value={selected.energy}/><Meter label="Hunger" value={selected.hunger}/><Meter label="Thirst" value={selected.thirst}/></div><div className="dossier-decision"><h3>Current decision</h3><strong>{selected.decision?.action??'Idle'}</strong><p>{selected.decision?.purpose} · {selected.decision?.source??'pending'}</p>{selected.decision?.reason&&<p>{selected.decision.reason}</p>}<button onClick={()=>{setIntelligenceSection("decisions");setNavigationRequest(v=>v+1);setVisitedIntelligence(true);setView("Intelligence");tactile()}}>Open decision history ↗</button></div><LifeSection citizen={(citizens[selected.id]??selected) as never}/>{worldId&&<CitizenAmbitions citizenId={selected.id} worldId={worldId}/>}</>:<div className="empty">Select a citizen on the world or in the directory.</div>}</div>}
   {(dock==='Civilization'||(dock==='Citizen'&&returnTo==='Civilization'))&&worldId&&<div hidden={dock!=='Civilization'}><CivilizationPanel worldId={worldId} onCitizen={id=>openCitizen(id,'Civilization')}/></div>}
   {(dock==='Social'||(dock==='Citizen'&&returnTo==='Social'))&&<div hidden={dock!=='Social'}><SocialPanel worldId={worldId} onCitizen={id=>openCitizen(id,'Social')}/></div>}
   {dock==="Timeline"&&<><TimelineControls checkpoints={checkpoints.data??[]} labels={labels.data??{}} tick={checkpointTick} name={checkpointLabel}
     preview={preview} playing={playing} busy={busy||pinning} onTick={t=>{setNotice("");setCheckpointTick(t);setPreview(false);setPlaying(false)}}
     onName={setCheckpointLabel} onPin={async()=>{if(!worldId||pinning)return;setPinning(true);setNotice("");try{await timelineApi.pin(worldId,checkpointTick,checkpointLabel.trim());await labels.refetch();setNotice("Checkpoint saved")}catch(e){setNotice(String(e))}finally{setPinning(false)}}}
     onPreview={()=>{setPlaying(false);setPreview(p=>!p);setDock(null);document.querySelector(".world-explorer")?.scrollIntoView({block:"start"})}} onPlay={()=>{if(playing){setPlaying(false);return}setCheckpointTick(checkpoints.data![0]);setPreview(true);setPlaying(true)}}
     onBranch={async()=>{if(await fork())setDock(null)}}/><p role="status">{notice}</p></>}
   {dock==="Telemetry"&&<TelemetryPanel history={history} latest={m}/>}
   {dock==='Journal'&&<div className="journal-reader">
     <label htmlFor="journal-search">Recent events <small>{journalEntries.length} shown</small></label>
     <input id="journal-search" type="search" placeholder="Find an event, citizen or tick" value={journalQuery} onChange={e=>setJournalQuery(e.target.value)}/>
     <div className="journal-grid">{journalEntries.map(e=>{
       const pos=eventPosition(e.payload), id=e.payload.citizen_id;
       return <article className="event" key={e.seq}><b>Tick {e.tick}</b><div><details><summary><strong>{e.kind.replaceAll('_',' ')}</strong></summary><dl>{Object.entries(e.payload).map(([key,value])=><div key={key}><dt>{key.replaceAll('_',' ')}</dt><dd>{typeof value==="object"?JSON.stringify(value):String(value)}</dd></div>)}</dl>{!Object.keys(e.payload).length&&<small>No additional event data.</small>}</details>
         {typeof id==='number'&&<small>{citizens[id]?.name??'Citizen'} #{id}</small>}</div>
         {pos!==undefined&&<button onClick={()=>{focusTile(pos)}}>Locate</button>}</article>;
     })}</div>{!journalEntries.length&&<p>{events.length?'No matching events.':'No events recorded yet.'}</p>}
   </div>}

  </section>}

 </main>
 {visitedIntelligence&&<div className="product-workspace" hidden={view!=="Intelligence"}><IntelligenceStudio key={worldId??"uninitialized"} worldId={worldId} citizens={state.data?.citizens??live} tick={state.data?.tick??tick} initialSection={intelligenceSection} navigationRequest={navigationRequest} visible={view==="Intelligence"} onWorld={()=>navigate("World")}/></div>} 
 {visitedExperiments&&<div className="product-workspace" hidden={view!=="Experiments"}><ExperimentStudio worldId={worldId}/></div>}
 </div>
}
export default function App(){return <QueryClientProvider client={client}><Suspense fallback={<div className="scene-loading">Loading studio…</div>}><Console/></Suspense></QueryClientProvider>}









