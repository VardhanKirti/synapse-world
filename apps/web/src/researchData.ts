import type { CitizenDTO, PlaceDTO, SettlementDTO } from "./types";
import type { Research } from "./api";

export type RelationEdge = {source:number;target:number;weight:number;affinity:number;trust:number;familiarity:number};
export function flattenCitizen(c:CitizenDTO):CitizenDTO {
  return {...c,...c.life} as CitizenDTO;
}
export function mean(values:number[]):number|null {
  return values.length ? values.reduce((sum,value)=>sum+value,0)/values.length : null;
}
export function numberValue(value:unknown):number|null {
  return typeof value==="number"&&Number.isFinite(value)?value:null;
}
export function distribution<T>(items:T[],key:(item:T)=>string) {
  const counts=new Map<string,number>();
  for(const item of items){const label=key(item);counts.set(label,(counts.get(label)??0)+1)}
  return [...counts].map(([label,value])=>({label,value})).sort((a,b)=>b.value-a.value||a.label.localeCompare(b.label));
}
export function relationEdges(citizens:CitizenDTO[], trades:Research["links"], mode:"trust"|"affinity"|"trade"):RelationEdge[] {
  const ids=new Set(citizens.map(c=>c.id)), grouped=new Map<string,RelationEdge>();
  if(mode==="trade"){
    for(const trade of trades){
      if(!ids.has(trade.source)||!ids.has(trade.target)||trade.source===trade.target)continue;
      const source=Math.min(trade.source,trade.target),target=Math.max(trade.source,trade.target);
      const key=`${source}:${target}`, existing=grouped.get(key);
      grouped.set(key,{source,target,weight:Math.max(existing?.weight??0,trade.trades),affinity:0,trust:0,familiarity:0});
    }
    return [...grouped.values()].filter(e=>e.weight>0);
  }
  // Relationships are directional in the simulation; aggregate both directions for the graph.
  const counts=new Map<string,number>();
  for(const c of citizens){
    for(const [id,relation] of Object.entries(c.relations??{})){
      const other=Number(id);if(!ids.has(other)||other===c.id||!Array.isArray(relation))continue;
      const source=Math.min(c.id,other),target=Math.max(c.id,other),key=`${source}:${target}`;
      const existing=grouped.get(key)??{source,target,weight:0,affinity:0,trust:0,familiarity:0};
      existing.affinity+=relation[0]??0;existing.trust+=relation[1]??0;existing.familiarity+=relation[2]??0;
      grouped.set(key,existing);counts.set(key,(counts.get(key)??0)+1);
    }
  }
  return [...grouped].map(([key,e])=>{
    const n=counts.get(key)!;
    const affinity=e.affinity/n,trust=e.trust/n,familiarity=e.familiarity/n;
    return {...e,affinity,trust,familiarity,weight:mode==="trust"?trust:Math.abs(affinity)};
  }).filter(e=>e.weight>0);
}
export function summarizeSociety(citizens:CitizenDTO[],settlements:SettlementDTO[],places:PlaceDTO[]) {
  const living=citizens.filter(c=>c.alive),total=(fn:(c:CitizenDTO)=>number)=>living.reduce((s,c)=>s+fn(c),0);
  const observed=(fn:(c:CitizenDTO)=>unknown)=>living.map(fn).map(numberValue).filter((n):n is number=>n!==null);
  return {
    population:citizens.length,alive:living.length,meanHealth:mean(living.map(c=>c.health/10)),wellbeing:mean(observed(c=>c.stress).map(v=>100-v/10)),
    cash:total(c=>c.credits),savings:total(c=>c.savings??0),debt:total(c=>c.debt??0),
    goals:distribution(living,c=>c.ambition||"Unassigned"),roles:distribution(living,c=>c.role),
    careers:distribution(living,c=>c.career_goal||c.role),loyalty:mean(observed(c=>c.loyalty).map(v=>v/10)),
    treasury:settlements.reduce((s,t)=>s+(t.treasury??0),0),
    businesses:places.filter(p=>p.owner_id!=null).length,
    staffed:places.filter(p=>living.some(c=>c.workplace===p.id)).length,
    buildings:places.length,
    opinion:mean(settlements.map(s=>numberValue(s.policy?.public_opinion)).filter((v):v is number=>v!==null).map(v=>v/10)),
  };
}
