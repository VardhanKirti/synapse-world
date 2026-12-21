import { useState } from "react";
import { civilizationStudyApi, type CivilizationStudy, type RecordedStudy } from "./api";
import { ComparisonChart } from "./ResearchCharts";
import { downloadJSON, Empty, formatNumber, Icon, Metric, Panel, pretty } from "./Workbench";
const studies=[
  {id:"personality",name:"Citizen personality",detail:"Compare diverse personalities with uniform traits across paired seeds."},
  {id:"scarcity",name:"Resource scarcity",detail:"Compare ordinary supply and a scheduled water regeneration crisis."},
  {id:"taxation",name:"Economic policy",detail:"Compare different income-tax rates, public resources and household outcomes."},
  {id:"civic_services",name:"Civic service capacity",detail:"Compare standard staffing with reduced emergency-service staff."},
  {id:"scalability",name:"Scalability",detail:"Measure 32, 100 and 500 citizens under identical seeded conditions."},
];
const metricLabels:Record<string,string>={survival_pct:"Survival",avg_health_pct:"Mean health",gini:"Wealth inequality",p95_ms:"P95 tick time",ticks_per_second:"Throughput",tax_revenue:"Tax revenue",public_spending:"Public spending",conservation_violations:"Conservation violations",savings:"Household savings",debt:"Household debt",businesses:"Businesses",elections:"Elections",settlement_trades:"Settlement trades",rivalry_events:"Rivalry events",mean_trust:"Mean directed trust",mean_affinity:"Mean directed affinity",mean_loyalty_pct:"Mean loyalty",public_opinion_pct:"Public opinion",civic_staff_coverage_pct:"Daytime civic staffing",wages_paid:"Wages paid",injuries:"Injuries",arrests:"Arrests"};
const unit=(key:string)=>key.endsWith("_pct")?"%":key==="p95_ms"?"ms":key==="ticks_per_second"?" /s":"";
const n=(value:number|null|undefined,d=2)=>formatNumber(value,d);

export function CivilizationResearch({worldId,initialStudy="personality",recordedOnly=false}:{worldId:string|null;initialStudy?:string;recordedOnly?:boolean}){
  const [study,setStudy]=useState(recordedOnly?"recorded":initialStudy),[seed,setSeed]=useState(42),[ticks,setTicks]=useState(initialStudy==="scalability"?50:350),
    [population,setPopulation]=useState(32),[count,setCount]=useState(3),[metric,setMetric]=useState("avg_health_pct"),
    [left,setLeft]=useState(worldId??""),[right,setRight]=useState(""),[suite,setSuite]=useState<CivilizationStudy|null>(null),
    [recorded,setRecorded]=useState<RecordedStudy|null>(null),[busy,setBusy]=useState(false),[error,setError]=useState("");
  const selected=studies.find(x=>x.id===study);
  const chooseStudy=(id:string)=>{setStudy(id);setSuite(null);setError("");if(id==="scalability"){setTicks(50);setCount(3)}else if(ticks<288)setTicks(350);};
  async function run(){
    if(busy)return;setBusy(true);setError("");
    try{
      if(study==="recorded"){setRecorded(await civilizationStudyApi.recorded(left.trim(),right.trim()));setSuite(null)}
      else {const result=await civilizationStudyApi.suite(study,seed,population,ticks,count);setSuite(result);setRecorded(null);const preferred=study==="scalability"?"p95_ms":study==="civic_services"?"civic_staff_coverage_pct":"avg_health_pct";setMetric(result.summaries.some(s=>s.metrics[preferred])?preferred:"avg_health_pct")}
    }catch(e){setError(String(e))}finally{setBusy(false)}
  }
  let ids:string[]=[];try{ids=JSON.parse(sessionStorage.getItem("synapse-world-history")??"[]")}catch{/* Empty history */}
  const metrics=suite?[...new Set(suite.summaries.flatMap(v=>Object.keys(v.metrics)))]:[];
  const canRun=study==="recorded"?!!left.trim()&&!!right.trim()&&left!==right:Number.isInteger(seed)&&seed>=0&&population>=1&&population<=100&&ticks>=10&&ticks<=(study==="scalability"?100:500)&&count>=1&&count<=3;
  return <>
    {!recordedOnly&&<div className="study-selector">{studies.map(s=><button key={s.id} className={s.id===study?"selected":""} disabled={busy} onClick={()=>chooseStudy(s.id)}><strong>{s.name}</strong><small>{s.detail}</small><Icon name="arrow" size={17}/></button>)}</div>}
    <Panel title={recordedOnly?"Select recorded worlds":selected?.name??"Study configuration"} detail={recordedOnly?"Compare existing saved worlds. No inference requests are made.":selected?.detail} action={<span className="lab-pill good">Offline · no AI calls</span>}>
      <form className="lab-study-form" onSubmit={e=>{e.preventDefault();void run()}}>{recordedOnly?<><datalist id="recorded-worlds">{ids.map(id=><option key={id} value={id}/>)}</datalist><label className="lab-control"><span>First world ID</span><input list="recorded-worlds" value={left} onChange={e=>setLeft(e.target.value)} placeholder="World identifier"/></label><label className="lab-control"><span>Second world ID</span><input list="recorded-worlds" value={right} onChange={e=>setRight(e.target.value)} placeholder="World identifier"/></label></>:<>
        <label className="lab-control"><span>Starting seed</span><input type="number" min={0} value={seed} onChange={e=>setSeed(+e.target.value)}/></label><label className="lab-control"><span>Population</span><input type="number" min={1} max={100} disabled={study==="scalability"} value={population} onChange={e=>setPopulation(+e.target.value)}/></label><label className="lab-control"><span>Ticks</span><input type="number" min={10} max={study==="scalability"?100:500} value={ticks} onChange={e=>setTicks(+e.target.value)}/></label><label className="lab-control"><span>Paired seeds</span><select value={count} onChange={e=>setCount(+e.target.value)}>{[1,2,3].map(v=><option key={v} value={v}>{v}</option>)}</select></label></>}
      <button type="submit" className="lab-primary" disabled={busy||!canRun}>{busy?"Collecting measurements…":"Run comparison"} <Icon name="arrow" size={16}/></button></form>
      {busy&&<div className="lab-progress"><span/><p>Running controlled simulations. Results appear when all variants are measured.</p></div>}{error&&<p className="lab-error" role="alert">{error}</p>}
    </Panel>
    {suite&&<>
      <div className="lab-metrics four"><Metric label="Completed runs" value={suite.runs.length}/><Metric label="Variants" value={suite.summaries.length}/><Metric label="Ticks per run" value={suite.ticks}/><Metric label="Conservation violations" value={suite.runs.reduce((sum,r)=>sum+r.conservation_violations,0)} tone="neutral"/></div>
      <Panel title="Outcome comparison" detail="Paired-seed means, dispersion and observed ranges." action={<div className="lab-head-actions"><select aria-label="Comparison metric" value={metric} onChange={e=>setMetric(e.target.value)}>{metrics.map(k=><option key={k} value={k}>{metricLabels[k]??pretty(k)}</option>)}</select><button className="lab-button" onClick={()=>downloadJSON(suite,"synapse-civilization-study.json")}><Icon name="download" size={16}/> Export</button></div>}><ComparisonChart unit={unit(metric)} entries={suite.summaries.flatMap(v=>v.metrics[metric]?[{label:v.variant,metric:v.metrics[metric]}]:[])}/></Panel>
      <Panel title="All measured metrics" detail="Meaningful measurements appear when the underlying simulation produces observations."><div className="lab-table-wrap"><table className="lab-table"><thead><tr><th>Metric</th>{suite.summaries.map(v=><th key={v.variant}>{pretty(v.variant)}</th>)}</tr></thead><tbody>{metrics.map(k=><tr key={k}><td><button className="lab-inline" onClick={()=>setMetric(k)}>{metricLabels[k]??pretty(k)} <Icon name="chart" size={13}/></button></td>{suite.summaries.map(v=><td key={v.variant}>{v.metrics[k]?`${n(v.metrics[k].mean)}${unit(k)} ± ${n(v.metrics[k].std)}`:"—"}</td>)}</tr>)}</tbody></table></div></Panel>
      <Panel title="Reproducibility" detail="Expand each run to inspect the measured state hash and individual result."><div className="lab-event-list">{suite.runs.map(r=><details key={`${r.variant}:${r.seed}`}><summary><small>Seed {r.seed}</small><b>{pretty(r.variant)}</b><span>{n(r.p95_ms)} ms p95</span></summary><pre>{JSON.stringify(r,null,2)}</pre></details>)}</div></Panel>
    </>}
    {recorded&&<Panel title="Recorded world outcomes" detail="Checkpoint metrics and world-specific provider usage." action={<button className="lab-button" onClick={()=>downloadJSON(recorded,"synapse-recorded-comparison.json")}><Icon name="download" size={16}/> Export</button>}>
      <p className={recorded.matched_initial_conditions_and_tick?"lab-notice":"lab-notice warning"}>{recorded.matched_initial_conditions_and_tick?"Matching scenario, seed, population and checkpoint tick.":"Different scenario, seed, population or checkpoint tick. Interpret this comparison as observational."}</p>
      <div className="lab-grid two">{recorded.worlds.map(w=><article className="lab-comparison-card" key={w.id}><h3>{pretty(w.ai_mode)} · memory {w.memory_enabled?"on":"off"}</h3><p>{w.scenario} · seed {w.seed} · tick {w.metrics.tick}</p><small className="lab-muted">{w.id}</small><div className="lab-mini-grid"><Metric label="Survival" value={`${n(w.metrics.survival_pct)}%`}/><Metric label="Health" value={`${n(w.metrics.avg_health_pct)}%`}/><Metric label="Gini" value={n(w.metrics.gini,3)}/></div><h4>All recorded provider attempts</h4><div className="lab-table-wrap"><table className="lab-table"><thead><tr><th>Provider</th><th>Attempts</th><th>Accepted</th><th>Reserved tokens</th><th>P95 ms</th></tr></thead><tbody>{w.providers.map(p=><tr key={p.provider}><td>{pretty(p.provider)}</td><td>{p.attempts}</td><td>{p.accepted}</td><td>{n(p.reserved_tokens,0)}</td><td>{n(p.p95_ms)}</td></tr>)}</tbody></table></div>{!w.providers.length&&<p className="lab-muted">No recorded provider attempts.</p>}</article>)}</div>
    </Panel>}
    {!suite&&!recorded&&!busy&&<Panel title="Results"><Empty icon="chart" title="Ready to compare" detail="Configure the study and run it to generate measured outcomes, charts and reproducibility evidence."/></Panel>}
  </>;
}
