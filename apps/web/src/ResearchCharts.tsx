import { useMemo, useState } from "react";
import { formatNumber, pretty } from "./Workbench";
import type { ExperimentSuite, MetricsOut } from "./api";

export const chartColors=["#397B65","#B9864C","#597BAA","#9C6C9A","#6B9192"];
export type SummaryMetric={mean:number;std:number;min?:number;max?:number};

export function ComparisonChart({entries,unit=""}:{entries:{label:string;metric:SummaryMetric}[];unit?:string}) {
  if(!entries.length)return <p className="lab-muted">No observations are available for this metric.</p>;
  const min=Math.min(0,...entries.map(e=>e.metric.mean-e.metric.std)),max=Math.max(1,...entries.map(e=>e.metric.mean+e.metric.std));
  const scale=(v:number)=>(v-min)/(max-min)*100;
  const origin=scale(0);
  return <figure className="comparison-chart">
    {entries.map((entry,i)=>{const {mean,std}=entry.metric;const value=scale(mean);return <div className="comparison-row" key={entry.label}>
      <div><span><i style={{background:chartColors[i%chartColors.length]}}/>{pretty(entry.label)}</span><b>{formatNumber(mean,2)}{unit} <small>± {formatNumber(std,2)}</small></b></div>
      <div className="comparison-track"><span className="comparison-zero" style={{left:`${origin}%`}}/><span className="comparison-fill" style={{left:`${Math.min(origin,value)}%`,width:`${Math.abs(value-origin)}%`,background:chartColors[i%chartColors.length]}}/><span className="comparison-error" style={{left:`${scale(mean-std)}%`,width:`${scale(mean+std)-scale(mean-std)}%`}}/></div>
      {entry.metric.min!=null&&entry.metric.max!=null&&<small>Across seeds: {formatNumber(entry.metric.min,2)}–{formatNumber(entry.metric.max,2)}{unit}</small>}
    </div>})}
    <figcaption>Mean · whisker shows one population standard deviation</figcaption>
  </figure>;
}

export function TrajectoryChart({suite,metric,runSeed}:{suite:ExperimentSuite;metric:keyof MetricsOut;runSeed:number|null}) {
  const [hover,setHover]=useState<number|null>(null);
  const curves=useMemo(()=>suite.summaries.map((policy,i)=>{
    const runs=suite.runs.filter(r=>r.policy===policy.policy&&(runSeed===null||r.seed===runSeed));
    const points=(runs[0]?.series??[]).flatMap((sample,index)=>{
      const values=runs.map(r=>r.series[index]?.[metric]).filter((v):v is number=>typeof v==="number"&&Number.isFinite(v));
      if(!values.length)return [];
      const mean=values.reduce((s,v)=>s+v,0)/values.length,std=Math.sqrt(values.reduce((s,v)=>s+(v-mean)**2,0)/values.length);
      return [{tick:sample.tick,mean,std}];
    });return {name:policy.policy,color:chartColors[i],points};
  }),[suite,metric,runSeed]);
  const all=curves.flatMap(c=>c.points),maxTick=Math.max(1,suite.ticks);
  if(!all.length)return <p className="lab-muted">No observations are available for this metric.</p>;
  const percentMetric=["avg_health_pct","survival_pct","avg_integrity_pct"].includes(metric);
  const lo=Math.min(0,...all.map(p=>p.mean-p.std)),hi=Math.max(percentMetric?100:1,...all.map(p=>p.mean+p.std));
  const x=(v:number)=>57+v/maxTick*720,y=(v:number)=>255-(v-lo)/(hi-lo)*220;
  const active=hover==null?null:all.reduce((a,b)=>Math.abs(a.tick-hover)<Math.abs(b.tick-hover)?a:b).tick;
  return <figure className="trajectory-chart">
    <div className="chart-legend">{curves.map(c=><span key={c.name}><i style={{background:c.color}}/>{pretty(c.name)}</span>)}<span>{runSeed===null?"Mean ± standard deviation":`Seed ${runSeed}`}</span></div>
    <svg viewBox="0 0 800 290" role="img" aria-label={`Paired experiment trajectory for ${pretty(metric)}`} onPointerMove={e=>{const bounds=e.currentTarget.getBoundingClientRect();const px=800*(e.clientX-bounds.left)/bounds.width;setHover(Math.max(0,Math.min(maxTick,(px-57)/720*maxTick)))}} onPointerLeave={()=>setHover(null)}>
      {Array.from({length:5},(_,i)=>lo+(hi-lo)*i/4).map((v,i)=><g key={i}><line x1="57" x2="777" y1={y(v)} y2={y(v)} stroke="#DCE4DC"/><text x="49" y={y(v)+4} textAnchor="end">{formatNumber(v,2)}</text></g>)}
      {Array.from({length:6},(_,i)=>Math.round(maxTick*i/5)).map((v,i)=><g key={i}><line x1={x(v)} x2={x(v)} y1="35" y2="255" stroke="#E9EDE8"/><text x={x(v)} y="274" textAnchor="middle">{v}</text></g>)}
      {curves.map(c=><g key={c.name}>{runSeed===null&&c.points.length>1&&<polygon fill={c.color} opacity=".13" points={[...c.points.map(p=>`${x(p.tick)},${y(p.mean+p.std)}`),...c.points.slice().reverse().map(p=>`${x(p.tick)},${y(p.mean-p.std)}`)].join(" ")}/>}<polyline points={c.points.map(p=>`${x(p.tick)},${y(p.mean)}`).join(" ")} stroke={c.color} strokeWidth="2.5" fill="none" strokeLinejoin="round"/>{c.points.map(p=><circle key={p.tick} cx={x(p.tick)} cy={y(p.mean)} r={2.2} fill={c.color}/>)}</g>)}
      {active!==null&&<line x1={x(active)} x2={x(active)} y1="35" y2="255" stroke="#52685E" strokeDasharray="4 4"/>}
    </svg>
    <div className="trajectory-scrub"><label>Inspect tick <input type="range" min={0} max={maxTick} value={hover??maxTick} onChange={e=>setHover(+e.target.value)}/></label><b>{active??maxTick}</b><div>{curves.map(c=>{const point=c.points.reduce<typeof c.points[number]|undefined>((a,b)=>!a||Math.abs(b.tick-(active??maxTick))<Math.abs(a.tick-(active??maxTick))?b:a,undefined);return <span key={c.name}>{pretty(c.name)} <strong>{formatNumber(point?.mean,2)}</strong></span>})}</div></div>
    <figcaption>Horizontal axis: simulation ticks</figcaption>
  </figure>;
}
