import { useMemo, useState } from "react";
import type { CitizenDTO, SettlementDTO } from "./types";
import type { Research } from "./api";
import { relationEdges } from "./researchData";
import { Empty, formatNumber, Icon, tactile } from "./Workbench";

const colors=["#317963","#B37A40","#577FAF","#9974A9","#5F8E9E","#BE6B61"];
type Mode="trust"|"affinity"|"trade";

export function NetworkAtlas({citizens,settlements,links,selected,onSelect}:{
  citizens:CitizenDTO[];settlements:SettlementDTO[];links:Research["links"];selected:number|null;onSelect:(id:number)=>void
}){
  const [mode,setMode]=useState<Mode>("trust"),[search,setSearch]=useState(""),[focus,setFocus]=useState(false),[connected,setConnected]=useState(false);
  const [zoom,setZoom]=useState(1);
  const edges=useMemo(()=>relationEdges(citizens,links,mode),[citizens,links,mode]);
  const degree=useMemo(()=>{
    const counts=new Map<number,number>();
    for(const edge of edges){counts.set(edge.source,(counts.get(edge.source)??0)+1);counts.set(edge.target,(counts.get(edge.target)??0)+1)}
    return counts;
  },[edges]);
  const homes=useMemo(()=>{
    const ids=[...new Set(citizens.map(c=>c.home??-1))];
    return ids.sort((a,b)=>a-b).map(id=>({id,name:settlements.find(s=>s.id===id)?.name??"Unassigned",citizens:citizens.filter(c=>(c.home??-1)===id)}));
  },[citizens,settlements]);
  const clusters=useMemo(()=>{
    const columns=Math.min(3,Math.max(1,homes.length)),rows=Math.max(1,Math.ceil(homes.length/columns));
    const areaWidth=900/columns,areaHeight=460/rows,radius=Math.min(105,areaWidth/2-21,areaHeight/2-31);
    return homes.map((home,index)=>({...home,cx:(index%columns+.5)*areaWidth,cy:(Math.floor(index/columns)+.5)*areaHeight,radius,color:colors[index%colors.length]}));
  },[homes]);
  const points=useMemo(()=>{
    const map=new Map<number,{x:number;y:number;color:string;citizen:CitizenDTO;radius:number}>();
    clusters.forEach(cluster=>{
      const members=cluster.citizens;
      members.forEach((citizen,i)=>{
        const distance=Math.sqrt(i/Math.max(1,members.length))*cluster.radius*.86,theta=i*2.399963;
        map.set(citizen.id,{x:cluster.cx+Math.cos(theta)*distance,y:cluster.cy+Math.sin(theta)*distance,color:cluster.color,citizen,radius:Math.max(2,Math.min(5,cluster.radius*.55/Math.sqrt(Math.max(1,members.length))))});
      });
    });
    return map;
  },[clusters]);
  const neighbors=new Set(edges.filter(e=>e.source===selected||e.target===selected).flatMap(e=>[e.source,e.target]));
  if(selected!==null)neighbors.add(selected);
  const matches=(c:CitizenDTO)=>!search||`${c.name} ${c.role}`.toLowerCase().includes(search.toLowerCase());
  const visible=citizens.filter(c=>(!connected||degree.has(c.id))&&(!focus||selected===null||neighbors.has(c.id)));
  const visibleIds=new Set(visible.map(c=>c.id));
  const filteredEdges=edges.filter(e=>visibleIds.has(e.source)&&visibleIds.has(e.target)).sort((a,b)=>b.weight-a.weight);
  const activeEdges=filteredEdges.filter(e=>e.source===selected||e.target===selected);
  const visibleEdges=[...activeEdges,...filteredEdges.filter(e=>e.source!==selected&&e.target!==selected).slice(0,400)];
  const selectedCitizen=citizens.find(c=>c.id===selected);
  const maxWeight=Math.max(1,...edges.map(e=>e.weight));
  const anchor=selected!==null ? points.get(selected) : undefined;
  const center=focus&&anchor?anchor:{x:450,y:230};
  const width=900/zoom,height=460/zoom;
  const graphBounds=`${center.x-width/2} ${center.y-height/2} ${width} ${height}`;
  function select(id:number){tactile();onSelect(id)}
  return <div className="social-atlas">
    <div className="atlas-controls">
      <div className="lab-segment" role="group" aria-label="Relationship type">
        {([["trust","Trust"],["affinity","Affinity"],["trade","Trade"]] as [Mode,string][]).map(([id,label])=><button key={id} aria-pressed={id===mode} className={id===mode?"selected":""} onClick={()=>{tactile();setMode(id)}}>{label}</button>)}
      </div>
      <label className="lab-search"><Icon name="search" size={16}/><input placeholder="Find citizen" aria-label="Find citizen" value={search} onChange={e=>setSearch(e.target.value)}/></label>
      <label className="lab-check"><input type="checkbox" checked={connected} onChange={e=>setConnected(e.target.checked)}/> Connected only</label>
      <button className="lab-button" disabled={selected===null} aria-pressed={focus} onClick={()=>setFocus(!focus)}>{focus?"Show all":"Focus selected"}</button>
      <div className="lab-segment"><button aria-label="Zoom out" onClick={()=>setZoom(z=>Math.max(.65,z/1.25))}>−</button><button aria-label="Fit graph" onClick={()=>{setZoom(1);setFocus(false)}}>Fit</button><button aria-label="Zoom in" onClick={()=>setZoom(z=>Math.min(3,z*1.25))}>+</button></div>
    </div>
    <div className="atlas-graph">
      {!visible.length?<Empty icon="network" title="No matching citizens" detail="Choose a different relationship or filter."/>:<svg viewBox={graphBounds} role="img" aria-label={`Citizen relationship graph showing ${mode}`}>
        {clusters.map(cluster=><g key={cluster.id}><circle cx={cluster.cx} cy={cluster.cy} r={cluster.radius} fill={cluster.color} opacity=".055" stroke={cluster.color} strokeDasharray="4 5"/><text x={cluster.cx} y={cluster.cy-cluster.radius-11} textAnchor="middle" className="atlas-place">{cluster.name}</text></g>)}
        {visibleEdges.map(edge=>{const a=points.get(edge.source),b=points.get(edge.target);if(!a||!b)return null;const active=edge.source===selected||edge.target===selected;return <line key={`${edge.source}:${edge.target}`} x1={a.x} y1={a.y} x2={b.x} y2={b.y} stroke={mode==="affinity"&&edge.affinity<0?"#B65F55":"#68927B"} strokeWidth={active?2.5:Math.max(.6,2*edge.weight/maxWeight)} opacity={active?.85:search&&(!matches(a.citizen)||!matches(b.citizen))?.08:.24}/>})}
        {visible.map(c=>{const p=points.get(c.id)!;const active=selected===c.id,match=matches(c);return <g key={c.id} onClick={()=>select(c.id)} onKeyDown={e=>{if(e.key==="Enter"||e.key===" ")select(c.id)}} tabIndex={active?0:-1} role="button" aria-label={`Inspect ${c.name}`} className="atlas-node" opacity={match?1:.15}>
          {active&&<circle cx={p.x} cy={p.y} r="12" fill="none" stroke="#24483B" strokeWidth="1.2"/>}
          <circle cx={p.x} cy={p.y} r={active?7:p.radius} fill={c.alive?p.color:"#A0A39C"} stroke="#fff" strokeWidth="1.2"/>
          {active&&<text x={p.x} y={p.y-17} textAnchor="middle" className="atlas-selected">{c.name}</text>}<title>{c.name} · {degree.get(c.id)??0} relations</title>
        </g>})}
      </svg>}
    </div>
    <div className="atlas-footer"><span>{visible.length} citizens · {formatNumber(filteredEdges.length,0)} relations{visibleEdges.length<filteredEdges.length?` · ${visibleEdges.length} strongest lines shown`:""}</span><span>{mode==="affinity"?"Green: positive affinity · red: negative affinity":mode==="trade"?"Line thickness: successful trades":"Line thickness: mean directed trust"}</span></div>
    <div className="atlas-details">
      <div><label htmlFor="atlas-agent" className="lab-label">Inspect citizen</label><select id="atlas-agent" value={selected??""} onChange={e=>{if(e.target.value!=="")select(+e.target.value)}}><option value="">Choose citizen</option>{citizens.filter(matches).map(c=><option key={c.id} value={c.id}>{c.name} · {c.role}</option>)}</select></div>
      {selectedCitizen?<div><strong>{selectedCitizen.name}</strong><span>{degree.get(selectedCitizen.id)??0} recorded connections · {settlements.find(s=>s.id===selectedCitizen.home)?.name??"Unassigned"}</span></div>:<div><strong>Explore relationships</strong><span>Select a node or a citizen from the directory.</span></div>}
      {selectedCitizen&&<div className="atlas-connections">{activeEdges.sort((a,b)=>b.weight-a.weight).slice(0,5).map(edge=>{const id=edge.source===selected?edge.target:edge.source;return <button key={id} className="lab-button" onClick={()=>select(id)}>{citizens.find(c=>c.id===id)?.name??`#${id}`}<b>{formatNumber(mode==="affinity"?edge.affinity:edge.weight,0)}</b></button>})}</div>}
    </div>
  </div>;
}
