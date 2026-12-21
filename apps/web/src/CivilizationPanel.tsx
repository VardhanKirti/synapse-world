import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import type { SettlementDTO } from "./types";
import { api, historyApi } from "./api";
import { useWorldStore } from "./store";
import { useViewStore } from "./world3d/viewStore";

export function focusTile(pos: number) {
  const map = useWorldStore.getState().map;
  if (map && pos >= 0 && pos < map.width * map.height) {
    useViewStore.getState().focusAt(pos % map.width + .5 - map.width / 2, Math.floor(pos / map.width) + .5 - map.height / 2);
    document.querySelector(".world-explorer")?.scrollIntoView({block:"start"});
  }
}

export function eventPosition(payload: Record<string, unknown>): number | undefined {
  if (typeof payload.pos === "number") return payload.pos;
  const state = useWorldStore.getState();
  for (const key of ["citizen_id", "victim", "from_id", "to_id", "suspect", "officer"]) {
    const id = payload[key];
    if (typeof id === "number" && state.citizens[id]) return state.citizens[id].pos;
  }
  if (typeof payload.place_id === "number") return state.places.find(p => p.id === payload.place_id)?.pos;
  if (typeof payload.settlement_id === "number") return state.settlements.find(s => s.id === payload.settlement_id)?.pos;
}

export function HistoryFeed({ worldId, citizen, settlement }: {worldId: string; citizen?: number; settlement?: number}) {
  const {data, isPending, error} = useQuery({
    queryKey: ["history", worldId, citizen, settlement],
    queryFn: () => historyApi.events(worldId, citizen, settlement),
    refetchInterval: 5000,
  });
  if (isPending) return <p>Loading history…</p>;
  if (error) return <p role="alert">History could not load.</p>;
  const events = data?.filter(e => !["plan_started", "plan_completed", "ate", "drank"].includes(e.kind)) ?? [];
  return <div className="archive-scroll">
    {events.length ? events.map(e => {
      const pos = eventPosition(e.payload);
      return <div className="event" key={e.seq}>
        <b>T{e.tick}</b> {e.kind.replaceAll("_", " ")}
        {typeof e.payload.amount === "number" && <span>{e.payload.amount} credits</span>}
        {pos !== undefined && <button onClick={() => focusTile(pos)}>Locate</button>}
      </div>;
    }) : <p className="muted">No significant retained events.</p>}
  </div>;
}

export function CitizenAmbitions({ citizenId, worldId }: {citizenId: number; worldId: string}) {
  const citizen = useWorldStore(s => s.citizens[citizenId]);
  if (!citizen) return null;
  return <section className="dossier-decision">
    <h3>Personal goals</h3>
    <p>{citizen.ambition || "Observing"} · career: {citizen.career_goal || citizen.role}</p>
    <p>Cash {citizen.credits} · savings {citizen.savings ?? 0} / {citizen.savings_target ?? 0} · debt {citizen.debt ?? 0}</p>
    <p>Loyalty {Math.round((citizen.loyalty ?? 500) / 10)}% · days without earnings {citizen.days_unemployed ?? 0}</p>
    <button onClick={() => { useWorldStore.getState().selectCitizen(citizenId); useViewStore.getState().setCameraMode("follow"); document.querySelector(".world-explorer")?.scrollIntoView({block:"start"}); }}>Follow citizen</button>
    <h3>Citizen history</h3>
    <HistoryFeed worldId={worldId} citizen={citizenId}/>
  </section>;
}


const policyOptions = [
  {key: "tax_pct", name: "Income tax", max: 30},
  {key: "relief_pct", name: "Public relief budget", max: 25},
];

function PolicyEditor({worldId, settlement}: {worldId: string; settlement: SettlementDTO}) {
  const [key, setKey] = useState("tax_pct");
  const [draft, setDraft] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  const [receipt, setReceipt] = useState<{key:string; value:number} | null>(null);
  const [error, setError] = useState("");
  const option = policyOptions.find(o => o.key === key)!;
  const current = settlement.policy?.[key];
  const input = draft ?? String(current ?? "");
  const value = Number(input);
  const valid = input.trim() !== "" && Number.isInteger(value) && value >= 0 && value <= option.max;
  const awaiting = receipt?.key === key && receipt.value !== current;
  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (!valid || sending || value === current || (awaiting && receipt?.value === value)) return;
    setSending(true); setError("");
    try {
      await api.submitCommand(worldId,"set_policy",{settlement_id:settlement.id,key,value},crypto.randomUUID());
      setReceipt({key,value}); setDraft(null);
    } catch (e) { setError(String(e)); }
    finally { setSending(false); }
  }
  return <form className="civic-policy" onSubmit={submit}>
    <h3>Change policy</h3>
    <label>Policy<select disabled={sending} value={key} onChange={e=>{setKey(e.target.value);setDraft(null);setError("")}}>
      {policyOptions.map(o=><option key={o.key} value={o.key}>{o.name}</option>)}</select></label>
    <label>Proposed rate (0–{option.max}%)<input disabled={sending} type="number" min={0} max={option.max} step={1} required value={input} onChange={e=>setDraft(e.target.value)}/></label>
    <p>Current rate <strong>{current == null ? "Unavailable" : current+"%"}</strong>{valid && value!==current && <> → <strong>{value}%</strong></>}</p>
    <button className="primary" disabled={sending || !valid || value===current || (awaiting && receipt?.value===value)}>{sending ? "Sending…" : "Queue policy change"}</button>
    {receipt?.key===key&&<p role="status">{current===receipt.value ? "Live rate matches the requested "+receipt.value+"%." : "Requested "+receipt.value+"%. Waiting for the simulation to update."}</p>}
    {error&&<p role="alert">{error}</p>}
  </form>;
}

export function CivilizationPanel({worldId,onCitizen}: {worldId:string; onCitizen:(id:number)=>void}) {
  const {places,settlements,citizens,map}=useWorldStore();
  const [selected,setSelected]=useState<number|null>(null);
  const [section,setSection]=useState("Government");
  const [building,setBuilding]=useState<number|null>(null);
  const [query,setQuery]=useState("");
  const st=settlements.find(s=>s.id===selected) ?? settlements[0];
  if (!st) return <p role="status">Waiting for settlements.</p>;
  const residents=Object.values(citizens).filter(c=>c.alive && c.home===st.id);
  const local=places.filter(p=>p.settlement_id===st.id);
  const matches=local.filter(p=>(p.name+" "+p.kind).toLowerCase().includes(query.trim().toLowerCase()));
  const place=matches.find(p=>p.id===building) ?? matches[0];
  const living=Object.values(citizens).filter(c=>c.alive);
  const employees=place ? living.filter(c=>c.workplace===place.id) : [];
  const nearby=place && map ? living.filter(c=>Math.abs(c.pos%map.width-place.pos%map.width)+Math.abs(Math.floor(c.pos/map.width)-Math.floor(place.pos/map.width))<=3) : [];
  const groups=new Map<string,number>();
  for(const c of residents) if(c.ambition) groups.set(c.ambition,(groups.get(c.ambition)??0)+1);
  function choose(id:number) {setSelected(id);setBuilding(null);setQuery("");}
  return <div className="civic-desk">
    <nav className="civic-directory" aria-label="Settlements"><h3>Settlements</h3>{settlements.map(s=>
      <button key={s.id} aria-pressed={s.id===st.id} onClick={()=>choose(s.id)}>{s.name}</button>)}</nav>
    <section className="civic-detail">
      <header><div><h3>{st.name}</h3><small>{residents.length} living residents · {local.length} buildings</small></div><button onClick={()=>focusTile(st.pos)}>Locate settlement</button></header>
      <div className="civic-sections" role="group" aria-label="Settlement information">{["Government","Buildings","Community","History"].map(name=>
        <button key={name} aria-pressed={section===name} onClick={()=>setSection(name)}>{name}</button>)}</div>
      {section==="Government"&&<>
        <dl className="civic-facts">{Object.entries({
          Leader:citizens[st.policy?.leader_id??-1]?.name??"Election pending",Treasury:(st.treasury??0)+" credits",
          "Public opinion":Math.round((st.policy?.public_opinion??0)/10)+"%", "Residents without earnings":(st.policy?.unemployment??0)+"%",
          "Income tax":(st.policy?.tax_pct??10)+"%", "Public relief":(st.policy?.relief_pct??5)+"%"
        }).map(([label,value])=><div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
        <PolicyEditor key={st.id} settlement={st} worldId={worldId}/>
        {Object.keys(st.prices??{}).length>0&&<><h4>Resource prices</h4><dl className="civic-facts">{Object.entries(st.prices!).map(([name,price])=><div key={name}><dt>{name}</dt><dd>{price} credits</dd></div>)}</dl></>}
      </>}
      {section==="Buildings"&&<div className="building-browser">
        <div><label>Find a building<input type="search" placeholder="Name or service" value={query} onChange={e=>setQuery(e.target.value)}/></label>
          <div className="building-list">{matches.map(p=><button key={p.id} aria-pressed={p.id===place?.id} onClick={()=>setBuilding(p.id)}>{p.name}<small>{p.kind}</small></button>)}</div>
        </div>
        {place?<article><header><h4>{place.name}</h4><button onClick={()=>focusTile(place.pos)}>Locate building</button></header>
          <p>{place.kind} · {place.owner_id==null?"Public / unassigned":citizens[place.owner_id]?.name??"Former resident"} · {place.revenue??0} credits revenue</p>
          {([["Employees",employees],["People nearby",nearby]] as const).map(([label,people])=><section key={label}><h4>{label} ({people.length})</h4>
            {people.length?people.map(c=><button key={c.id} onClick={()=>onCitizen(c.id)}>{c.name} · {c.action??"idle"}</button>):<p>None currently recorded.</p>}</section>)}
        </article>:<p>{local.length?"No buildings match your search.":"No buildings recorded in this settlement."}</p>}
      </div>}
      {section==="Community"&&<><h4>Resident ambitions</h4>{groups.size?<dl className="civic-facts">{Array.from(groups,([name,count])=><div key={name}><dt>{name}</dt><dd>{count}</dd></div>)}</dl>:<p>No ambitions recorded.</p>}
        <h4>Relations with other settlements</h4>{settlements.length===1&&<p>No other settlements.</p>}{settlements.filter(s=>s.id!==st.id).map(s=><button className="relation-link" key={s.id} onClick={()=>choose(s.id)}><strong>{s.name}</strong><span>Relation {st.policy?.["relation_"+s.id]??0} · {st.policy?.["trade_"+s.id]??0} units traded</span></button>)}</>}
      {section==="History"&&<HistoryFeed settlement={st.id} worldId={worldId}/>}
    </section>
  </div>;
}
