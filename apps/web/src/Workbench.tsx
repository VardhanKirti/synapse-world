import type { ReactNode } from "react";
import { BrandMark } from "./BrandMark";

export type LabIcon = "overview"|"people"|"network"|"economy"|"memory"|"model"|"chart"|"flask"|"shield"|"compare"|"search"|"download"|"arrow"|"clock"|"world"|"check"|"warning";
export function Icon({name,size=18}:{name:LabIcon;size?:number}) {
  const paths:Record<LabIcon,ReactNode> = {
    overview:<><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/></>,
    people:<><circle cx="9" cy="8" r="3"/><path d="M3 20v-2a6 6 0 0 1 12 0v2M16 5a3 3 0 0 1 0 6m3 9v-2a5 5 0 0 0-3-4.6"/></>,
    network:<><circle cx="12" cy="5" r="2.5"/><circle cx="5" cy="18" r="2.5"/><circle cx="19" cy="18" r="2.5"/><path d="m11 7-5 9m7-9 5 9M8 18h8"/></>,
    economy:<><path d="M3 8 12 3l9 5H3Zm2 3v7m5-7v7m4-7v7m5-7v7M3 21h18"/></>,
    memory:<><rect x="4" y="3" width="16" height="18" rx="2"/><path d="M8 7h8M8 11h8M8 15h5"/></>,
    model:<><rect x="6" y="6" width="12" height="12" rx="2"/><path d="M9 2v4m6-4v4M9 18v4m6-4v4M2 9h4m-4 6h4m12-6h4m-4 6h4"/><circle cx="12" cy="12" r="2"/></>,
    chart:<><path d="M3 3v18h18M7 16l4-5 4 2 6-8"/><circle cx="21" cy="5" r="1"/></>,
    flask:<><path d="M9 3h6m-5 0v7L4 19a1.5 1.5 0 0 0 1.3 2h13.4A1.5 1.5 0 0 0 20 19l-6-9V3M8 15h8"/></>,
    shield:<><path d="m12 3 8 3v6c0 4-3 7-8 9-5-2-8-5-8-9V6l8-3Z"/><path d="m8 12 3 3 5-6"/></>,
    compare:<><rect x="3" y="5" width="7" height="14" rx="1"/><rect x="14" y="5" width="7" height="14" rx="1"/><path d="M6 10h1m-1 4h1m10-4h1m-1 4h1"/></>,
    search:<><circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5"/></>,
    download:<><path d="M12 3v12m-4-4 4 4 4-4M4 17v4h16v-4"/></>,
    arrow:<path d="M5 12h14m-5-5 5 5-5 5"/>,
    clock:<><circle cx="12" cy="12" r="9"/><path d="M12 6v6l4 2"/></>,
    world:<><circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c5 4 5 14 0 18-5-4-5-14 0-18Z"/></>,
    check:<path d="m5 12 4 4L19 6"/>,
    warning:<><path d="M12 3 2 20h20L12 3Zm0 6v5m0 3v.1"/></>,
  };
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{paths[name]}</svg>;
}
export function tactile() {
  if(typeof navigator!=="undefined" && "vibrate" in navigator && !window.matchMedia("(prefers-reduced-motion: reduce)").matches) navigator.vibrate(8);
}
export const formatNumber=(value:number|null|undefined,digits=1)=>value==null||!Number.isFinite(value)?"—":value.toLocaleString(undefined,{maximumFractionDigits:digits});
export const pretty=(value:string)=>value.replaceAll("_"," ").replace(/^./,c=>c.toUpperCase());
export interface WorkbenchSection<T extends string> {id:T;title:string;icon:LabIcon;description:string;group:string}
export function Workbench<T extends string>({title,description,sections,active,onSelect,children,context,action}:{
  title:string;description:string;sections:WorkbenchSection<T>[];active:T;onSelect:(value:T)=>void;children:ReactNode;context?:ReactNode;action?:ReactNode;
}) {
  const current=sections.find(s=>s.id===active)!;
  const groups=[...new Set(sections.map(s=>s.group))];
  return <main className="lab-workspace">
    <aside className="lab-sidebar" aria-label={`${title} navigation`}>
      <div className="lab-sidebar-head"><BrandMark/><div><strong>{title}</strong><small>{description}</small></div></div>
      <nav>{groups.map(group=><div key={group} className="lab-nav-group"><span>{group}</span>{sections.filter(s=>s.group===group).map(section=><button key={section.id} aria-current={section.id===active?"page":undefined} className={section.id===active?"selected":""} onClick={()=>{if(active!==section.id){tactile();onSelect(section.id)}}}><Icon name={section.icon}/><span>{section.title}</span>{section.id===active&&<i/>}</button>)}</div>)}</nav>
      {context&&<div className="lab-context">{context}</div>}
    </aside>
    <div className="lab-main">
      <header className="lab-page-head"><div><div className="lab-breadcrumb">{title}<span>/</span>{current.group}</div><h1>{current.title}</h1><p>{current.description}</p></div>{action&&<div className="lab-head-action">{action}</div>}</header>
      <div className="lab-content">{children}</div>
    </div>
  </main>;
}
export function Metric({label,value,hint,icon,tone="neutral"}:{label:string;value:ReactNode;hint?:ReactNode;icon?:LabIcon;tone?:"neutral"|"good"|"warn"}) {
  return <div className={`lab-metric ${tone}`}><div className="lab-metric-label">{label}{icon&&<Icon name={icon} size={17}/>}</div><strong>{value}</strong>{hint&&<small>{hint}</small>}</div>;
}
export function Panel({title,detail,action,children,className=""}:{title:string;detail?:string;action?:ReactNode;children:ReactNode;className?:string}) {
  return <section className={`lab-panel ${className}`}><header><div><h2>{title}</h2>{detail&&<p>{detail}</p>}</div>{action}</header>{children}</section>;
}
export function Empty({title,detail,action,icon="overview"}:{title:string;detail:string;action?:ReactNode;icon?:LabIcon}) {
  return <div className="lab-empty"><span><Icon name={icon} size={24}/></span><h3>{title}</h3><p>{detail}</p>{action}</div>;
}
export function Bars({entries,max,color="teal",suffix=""}:{entries:{label:string;value:number;display?:string}[];max?:number;color?:"teal"|"gold"|"red";suffix?:string}) {
  const ceiling=Math.max(1,max??0,...entries.map(e=>Math.abs(e.value)));
  if(!entries.length)return <p className="lab-muted">No observations yet.</p>;
  return <div className="lab-bars">{entries.map((e,i)=><div key={`${e.label}-${i}`} className="lab-bar-row"><span title={e.label}>{e.label}</span><div className="lab-bar-track"><i className={color} style={{width:`${Math.min(100,Math.abs(e.value)/ceiling*100)}%`}}/></div><b>{e.display??`${formatNumber(e.value)}${suffix}`}</b></div>)}</div>;
}
export function downloadJSON(data:unknown,name:string) {
  const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:"application/json"}));
  const a=document.createElement("a");a.href=url;a.download=name;a.click();URL.revokeObjectURL(url);
}
