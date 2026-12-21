import { useState } from "react";
import { api, type MetricsOut } from "./api";

const settings = [
  ["water","Water regeneration"], ["food","Food regeneration"],
  ["wood","Wood regeneration"], ["trade","Trade friction"],
] as const;

export function InterventionPanel({worldId}: {worldId:string}) {
  const [setting,setSetting]=useState("water"), [input,setInput]=useState("4");
  const [pending,setPending]=useState(false), [message,setMessage]=useState("");
  const trade=setting==="trade", limit=trade?100:50, value=Number(input);
  const valid=input.trim()!=="" && Number.isInteger(value) && value>=0 && value<=limit;
  async function submit(e:React.FormEvent) {
    e.preventDefault();
    if(pending || !valid) return;
    setPending(true); setMessage("");
    try {
      await api.submitCommand(worldId,trade?"set_trade_friction":"set_regeneration",trade?{pct:value}:{resource:setting,amount:value},crypto.randomUUID());
      setMessage("Queued "+(trade?"trade friction at "+value+"%":setting+" regeneration at "+value)+" for the next simulation tick.");
    } catch(error) { setMessage(String(error)); } finally {setPending(false);}
  }
  return <form className="intervention-editor" onSubmit={submit}>
    <fieldset disabled={pending}><legend>Environmental setting</legend><div className="civic-sections">{settings.map(([id,label])=>
      <button type="button" key={id} aria-pressed={setting===id} onClick={()=>{setSetting(id);setMessage("")}}>{label}</button>)}</div></fieldset>
    <label>{trade?"Trade friction (%)":"Regeneration amount"}<input type="number" required min={0} max={limit} step={1} disabled={pending} value={input} onChange={e=>{setInput(e.target.value);setMessage("")}}/></label>
    <small>Whole numbers from 0 to {limit}.</small>
    <button className="primary" disabled={pending||!valid}>{pending?"Sending…":"Queue intervention"}</button>
    <p role="status">{message}</p>
  </form>;
}

const measures = [
  ["avg_health_pct","Mean health","%"],["food_total","Food stock",""],["water_total","Water stock",""],
  ["wood_total","Wood stock",""],["gini","Wealth inequality",""],["survival_pct","Survival","%"]
] as const;
type Measure=typeof measures[number][0];

export function TelemetryPanel({history,latest}: {history:MetricsOut[]; latest?:MetricsOut}) {
  const [key,setKey]=useState<Measure>("avg_health_pct");
  const [tick,setTick]=useState<number|null>(null);
  const [,name,unit]=measures.find(m=>m[0]===key)!;
  const samples=history.filter(m=>m[key]!=null);
  const last=samples.at(-1);
  const sample=samples.find(m=>m.tick===tick)??last;
  const ceiling=Math.max(unit==="%"?100:1,...samples.map(s=>s[key]??0));
  return <div className="telemetry-reader"><div className="telemetry-measures">{measures.map(([id,label,suffix])=>
    <button key={id} aria-pressed={id===key} onClick={()=>{setKey(id);setTick(null)}}><span>{label}</span><strong>{latest?.[id]==null?"—":latest[id].toLocaleString()+suffix}</strong></button>)}</div>
    <section className="telemetry-detail"><h3>{name} over time</h3>
      {sample && last?<><p><strong>{sample[key]?.toLocaleString()}{unit}</strong> at tick {sample.tick} · {samples.length} observations</p>
        <div className="telemetry-bars" aria-hidden="true">{samples.map(s=><i key={s.tick} data-selected={s.tick===sample.tick} style={{height:(s[key]??0)/ceiling*100+"%"}}/>)}</div>
        <label>Inspect recorded tick<input type="range" min={0} max={samples.length-1} value={samples.indexOf(sample)} onChange={e=>setTick(samples[Number(e.target.value)].tick)}/></label>
        <button disabled={tick===null} onClick={()=>setTick(null)}>Follow latest tick</button></>:<p>Waiting for measurements.</p>}
    </section></div>;
}
