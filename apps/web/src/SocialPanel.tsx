import { useEffect, useMemo, useRef, useState } from "react";
import { API_BASE } from "./api";
import { clockAt, TICKS_PER_HOUR, type Clock } from "./clock";
import { useWorldStore, type WorldEvent } from "./store";
import type { ChatMessage, PlaceDTO } from "./types";

type Citizens = ReturnType<typeof useWorldStore.getState>["citizens"];
type Citizen = Citizens[number];

const nameOf = (cs: Citizens, id: unknown) => {
  const c = typeof id === "number" ? cs[id] : undefined;
  return c?.name || (typeof id === "number" ? `Citizen #${id}` : "Someone");
};
const humanise = (s?: string | null) => (s ? s.replaceAll("_", " ").replace(/^./, (c) => c.toUpperCase()) : "Idle");
const hoursLeft = (ticks: number) => Math.max(0, ticks / TICKS_PER_HOUR);
const fmtHours = (h: number) => (h < 1 ? `${Math.round(h * 60)} min` : `${h.toFixed(1)} h`);

function NameButton({ id, cs, onCitizen }: { id: number; cs: Citizens; onCitizen:(id:number)=>void }) {
  return <button type="button" className="sp-name" onClick={() => onCitizen(id)}>{nameOf(cs, id)}</button>;
}

/* ---------- Clock chip ---------- */
const PHASES: Record<Clock["phase"], string> = { wake: "Wake", work: "Work", lunch: "Lunch", commute: "Commute", evening: "Evening", sleep: "Sleep" };
export function ClockChip({ tick }: { tick: number }) {
  const c = clockAt(tick);
  return (
    <div className="clock-chip" role="status" aria-label={`Day ${c.day}, ${c.label}, ${PHASES[c.phase]}`} title="In-game clock. Tick 0 is 06:00 IST; 12 ticks pass each hour.">
      {c.isDay ? (
        <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><circle cx="12" cy="12" r="4.5" fill="#f3d58a" /><g stroke="#f3d58a" strokeWidth="1.8" strokeLinecap="round">{[0, 45, 90, 135, 180, 225, 270, 315].map((a) => <line key={a} x1="12" y1="2.5" x2="12" y2="5" transform={`rotate(${a} 12 12)`} />)}</g></svg>
      ) : (
        <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path d="M19 14.5A8 8 0 0 1 9.5 5a8 8 0 1 0 9.5 9.5z" fill="#cfd8f0" /></svg>
      )}
      <div className="clock-text"><strong>Day {c.day} · {c.label.replace(" IST", "")} IST</strong><span>{PHASES[c.phase]}</span></div>
      <div className="clock-daylight" aria-hidden="true"><i style={{ width: `${Math.round(c.daylight * 100)}%` }} /></div>
    </div>
  );
}

/* ---------- Relationships ---------- */
function Relationships({ citizen, cs, onCitizen }: { citizen: Citizen; cs: Citizens; onCitizen:(id:number)=>void }) {
  const rows = Object.entries(citizen.relations ?? {}).map(([id, r]) => ({ id: +id, aff: r[0], trust: r[1], fam: r[2] }));
  const friends = rows.filter((r) => r.aff > 0).sort((a, b) => b.aff - a.aff).slice(0, 3);
  const rivals = rows.filter((r) => r.aff < 0).sort((a, b) => a.aff - b.aff).slice(0, 3);
  const list = (title: string, items: typeof rows, cls: string) => (
    <div className="sp-rel-col">
      <h4>{title}</h4>
      {items.length === 0 && <p className="muted">None yet.</p>}
      {items.map((r) => (
        <div className="sp-rel" key={r.id}>
          <NameButton onCitizen={onCitizen} id={r.id} cs={cs} />
          <div className={`sp-aff ${cls}`} role="img" aria-label={`Affinity ${r.aff} of 1000`} title={`Affinity ${r.aff} (-1000 to 1000)`}><i style={{ width: `${Math.min(100, Math.abs(r.aff) / 10)}%` }} /></div>
          <small title="Trust, familiarity (0 to 1000)">trust {Math.round(r.trust / 10)}% · known {Math.round(r.fam / 10)}%</small>
        </div>
      ))}
    </div>
  );
  return (
    <section className="sp-relationships" aria-label={`Relationships of ${citizen.name}`}>
      <h3>Relationships · {citizen.name}</h3>
      <div className="sp-rel-grid">{list("Friends", friends, "pos")}{list("Rivals", rivals, "neg")}</div>
    </section>
  );
}

/* ---------- Source badge + sentiment ---------- */
export function SourceBadge({ source }: { source: ChatMessage["source"] }) {
  return source === "llm"
    ? <span className="sp-badge ai" title="Written by an AI language model for this moment in the simulation.">AI</span>
    : <span className="sp-badge fallback" title="Offline fallback: a template line used because no model answered in time.">offline fallback</span>;
}
const SENT = ["Hostile", "Cold", "Neutral", "Warm", "Affectionate"];
function Sentiment({ v }: { v: number }) {
  const s = Math.max(-2, Math.min(2, Math.round(v)));
  return <span className={`sp-sent s${s < 0 ? "n" + -s : s}`} title={`Sentiment ${s > 0 ? "+" : ""}${s}: ${SENT[s + 2]}`} aria-label={`Sentiment ${s}: ${SENT[s + 2]}`}>
    {[-2, -1, 0, 1, 2].map((i) => <i key={i} className={i === s ? "on" : ""} />)}
  </span>;
}

/* ---------- Event phrasing ---------- */
const NOTABLE = new Set(["citizen_died", "citizen_injured", "rescued", "treated", "arrested", "crime", "released", "passed_by", "loan_granted", "rescue_started", "admitted"]);
const EMERGENCY = new Set(["citizen_died", "citizen_injured", "rescued", "treated", "arrested", "crime", "rescue_started", "admitted", "passed_by"]);
function describe(e: WorldEvent, cs: Citizens): { text: string; tone: "bad" | "good" | "info" } {
  const p = e.payload as Record<string, number | string | undefined>;
  const n = (k: string) => nameOf(cs, p[k]);
  switch (e.kind) {
    case "citizen_died": return { tone: "bad", text: `${n("citizen_id")} died of ${humanise(String(p.cause ?? "unknown causes")).toLowerCase()}${p.killed_by != null ? `, killed by ${n("killed_by")}` : ""}.` };
    case "citizen_injured": return { tone: "bad", text: `${n("citizen_id")} was injured (${humanise(String(p.how ?? "an accident")).toLowerCase()}${p.by != null ? ` by ${n("by")}` : ""}). Needs help within ${fmtHours(hoursLeft(Number(p.deadline ?? e.tick) - e.tick))}.` };
    case "rescue_started": return { tone: "good", text: `${n("helper")} is going to help ${n("victim")}.` };
    case "rescued": return { tone: "good", text: `${n("helper")} rescued ${n("victim")} with ${fmtHours(Number(p.minutes_left ?? 0) / 60)} to spare.` };
    case "passed_by": return { tone: "bad", text: `${n("citizen_id")} walked past the injured ${n("victim")}.` };
    case "admitted": return { tone: "info", text: `${n("citizen_id")} was admitted to hospital, brought by ${n("helper")}.` };
    case "treated": return { tone: "good", text: `${n("citizen_id")} was treated at hospital (fee ${p.fee ?? 0}).` };
    case "crime": return { tone: "bad", text: `${n("criminal")} committed ${humanise(String(p.kind ?? "a crime")).toLowerCase()} against ${n("victim")}${Number(p.amount) ? ` (${p.amount} credits)` : ""}.` };
    case "arrested": return { tone: "info", text: `${n("officer")} arrested ${n("suspect")}; sentence ${fmtHours(hoursLeft(Number(p.sentence ?? 0)))}.` };
    case "released": return { tone: "info", text: `${n("citizen_id")} was released from custody.` };
    case "loan_granted": return { tone: "info", text: `${n("citizen_id")} received a loan of ${p.amount ?? 0} credits from ${n("banker")}.` };
    default: return { tone: "info", text: humanise(e.kind) };
  }
}
const involves = (e: WorldEvent, id: number) => Object.values(e.payload).includes(id);

/* ---------- Main panel ---------- */
interface ChatStatus { llm_exchanges?: number; fallback_exchanges?: number; last_provider?: string | null; enabled?: boolean; reason?: string; last_error?: string | null; [k: string]: unknown }
type Group = { key: string; a: number; b: number; msgs: ChatMessage[] };

export function SocialPanel({ worldId, onCitizen }: { worldId: string | null; onCitizen:(id:number)=>void }) {
  const chat = useWorldStore((s) => s.chat);
  const events = useWorldStore((s) => s.events);
  const cs = useWorldStore((s) => s.citizens);
  const selId = useWorldStore((s) => s.selectedCitizenId);
  const [tab, setTab] = useState<"feed" | "watch">("feed");
  const [filter, setFilter] = useState<"all" | "selected" | "crime">("all");
  const [q, setQ] = useState("");
  const [status, setStatus] = useState<ChatStatus | null>(null);
  const [statusErr, setStatusErr] = useState(false);
  const scroller = useRef<HTMLDivElement>(null);
  const stick = useRef(true);
  const sel = selId != null ? cs[selId] : undefined;

  useEffect(() => {
    if (!worldId) return;
    let live = true;
    const load = async () => {
      try {
        const r = await fetch(`${API_BASE}/worlds/${worldId}/chat-status`);
        if (!r.ok) throw new Error(String(r.status));
        const j = (await r.json()) as ChatStatus;
        if (live) { setStatus(j); setStatusErr(false); }
      } catch { if (live) setStatusErr(true); }
    };
    void load();
    const t = setInterval(load, 5000);
    return () => { live = false; clearInterval(t); };
  }, [worldId]);

  const groups = useMemo(() => {
    const needle = q.trim().toLowerCase();
    const crimeTicks = new Set(events.filter((e) => EMERGENCY.has(e.kind)).map((e) => e.tick));
    const crimeIds = new Set<number>();
    events.filter((e) => EMERGENCY.has(e.kind)).forEach((e) => Object.values(e.payload).forEach((v) => typeof v === "number" && crimeIds.add(v)));
    const out: Group[] = [];
    for (const m of chat) {
      if (filter === "selected" && (selId == null || (m.from !== selId && m.to !== selId))) continue;
      if (filter === "crime" && !(m.topic.match(/crime|police|theft|robb|injur|hospital|rescue|emerg|help|danger/i) || (crimeIds.has(m.from) && crimeIds.has(m.to) && crimeTicks.has(m.tick)))) continue;
      if (needle && !`${m.text} ${m.topic} ${nameOf(cs, m.from)} ${nameOf(cs, m.to)}`.toLowerCase().includes(needle)) continue;
      const last = out[out.length - 1];
      const same = last && ((last.a === m.from && last.b === m.to) || (last.a === m.to && last.b === m.from));
      if (same) last.msgs.push(m); else out.push({ key: `${m.id}`, a: m.from, b: m.to, msgs: [m] });
    }
    return out;
  }, [chat, events, filter, q, selId, cs]);

  const watch = useMemo(() => events.filter((e) => NOTABLE.has(e.kind)).slice(-40).reverse(), [events]);

  useEffect(() => {
    const el = scroller.current;
    if (el && stick.current && tab === "feed") el.scrollTop = el.scrollHeight;
  }, [groups, tab]);

  const statusLine = !worldId || statusErr
    ? "Conversation status unavailable."
    : status && status.enabled === false ? "Conversations paused: world not running."
    : status ? `${status.llm_exchanges ?? 0} model-written · ${status.fallback_exchanges ?? 0} offline fallback${status.last_provider ? ` · last provider ${status.last_provider}` : ""}`
    : "Checking conversation status…";

  return (
    <div className="social-panel">
      <div className="sp-tabs" role="tablist" aria-label="Social views">
        {([["feed", "Conversations"], ["watch", "Town watch"]] as const).map(([id, label]) => (
          <button key={id} role="tab" aria-selected={tab === id} className={tab === id ? "active" : ""} onClick={() => setTab(id)}>{label}</button>
        ))}
        <span className={`sp-status ${status && status.enabled !== false && !statusErr ? "ok" : ""}`} role="status">{statusLine}</span>
      </div>

      {tab === "feed" && <>
        <div className="sp-filters">
          <div role="group" aria-label="Feed filter">
            {([["all", "All"], ["selected", sel ? `Selected: ${sel.name}` : "Selected citizen"], ["crime", "Crime & emergencies"]] as const).map(([id, label]) => (
              <button key={id} aria-pressed={filter === id} className={filter === id ? "active" : ""} onClick={() => setFilter(id)}>{label}</button>
            ))}
          </div>
          <label className="sp-search"><span className="sr-only">Search conversations</span><input type="search" placeholder="Search text, topic or name" value={q} onChange={(e) => setQ(e.target.value)} /></label>
        </div>
        <div className="sp-feed" ref={scroller} aria-live="polite" aria-label="Conversation feed" tabIndex={0}
          onScroll={(e) => { const el = e.currentTarget; stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 40; }}>
          {groups.length === 0 && <p className="empty">{chat.length ? "No conversations match this filter." : "No conversations yet. Citizens talk when they meet."}</p>}
          {groups.map((g) => (
            <article className="sp-card" key={g.key}>
              <header><NameButton onCitizen={onCitizen} id={g.a} cs={cs} /><span aria-hidden="true">↔</span><NameButton onCitizen={onCitizen} id={g.b} cs={cs} /></header>
              {g.msgs.map((m) => (
                <div className="sp-msg" key={m.id}>
                  <div className="sp-meta">
                    <span className="sp-who">{nameOf(cs, m.from)} → {nameOf(cs, m.to)}</span>
                    {m.topic && <span className="sp-chip">{m.topic}</span>}
                    <Sentiment v={m.sentiment} />
                    <SourceBadge source={m.source} />
                    <time title={`Tick ${m.tick}`}>{clockAt(m.tick).label}</time>
                  </div>
                  <p>{m.text}</p>
                </div>
              ))}
            </article>
          ))}
        </div>
        {sel && <Relationships onCitizen={onCitizen} citizen={sel} cs={cs} />}
      </>}

      {tab === "watch" && (
        <div className="sp-watch" aria-live="polite" aria-label="Town watch">
          {watch.length === 0 && <p className="empty">Nothing notable has happened yet.</p>}
          {watch.map((e) => { const d = describe(e, cs); return (
            <div key={e.seq} className={`sp-event ${d.tone}${selId != null && involves(e, selId) ? " mine" : ""}`}>
              <time title={`Tick ${e.tick}`}>Day {clockAt(e.tick).day} · {clockAt(e.tick).label.replace(" IST", "")}</time>
              <span>{d.text}</span>
            </div>
          ); })}
        </div>
      )}
    </div>
  );
}

/* ---------- Life section for the dossier ---------- */
const TIP = {
  hunger: "Hunger (0-1000, lower is better). Starving for 2 days with no money to buy food means death.",
  thirst: "Thirst (0-1000, lower is better). No water for a whole day means death.",
  energy: "Energy (0-1000). Low energy slows work; citizens sleep to recover.",
  heat: "Body heat. 500-700 is comfortable. Freezing for half a day means death.",
  stress: "Stress (0-1000, lower is better). High stress pushes citizens toward crime and poor decisions.",
  health: "Health (0-1000). An untreated wound means death at its deadline unless someone rescues the citizen and the hospital treats it.",
  reputation: "Reputation (0-1000, shown as %). Built by honest work and helping; crime damages it.",
};
function LifeBar({ label, value, tip, band, invert }: { label: string; value: number; tip: string; band?: [number, number]; invert?: boolean }) {
  const pct = Math.max(0, Math.min(100, value / 10));
  const bad = band ? value < band[0] - 100 || value > band[1] + 100 : invert ? value > 700 : value < 250;
  const ok = band ? value >= band[0] && value <= band[1] : false;
  return (
    <div className="life-bar" title={tip}>
      <div className="metric-label"><span>{label}</span><span>{Math.round(pct)}%</span></div>
      <div className="meter" role="meter" aria-label={label} aria-valuemin={0} aria-valuemax={1000} aria-valuenow={Math.round(value)}>
        <i className={bad ? "bad" : ok ? "ok" : ""} style={{ width: `${pct}%` }} />
        {band && <b style={{ left: `${band[0] / 10}%`, width: `${(band[1] - band[0]) / 10}%` }} />}
      </div>
    </div>
  );
}
function status(c: Citizen, tick: number): { label: string; cls: string } {
  if (!c.alive) return { label: "Deceased", cls: "dead" };
  if (c.jailed) return { label: "In custody", cls: "jail" };
  if (c.wounded) {
    if (c.carried_by != null || (c.in_care_until ?? 0) > tick) return { label: "In hospital", cls: "care" };
    return { label: `Injured · rescue within ${fmtHours(hoursLeft((c.wound_until ?? tick) - tick))}`, cls: "hurt" };
  }
  if ((c.in_care_until ?? 0) > tick) return { label: "In hospital", cls: "care" };
  if (c.wanted) return { label: "Wanted", cls: "wanted" };
  return { label: "Healthy", cls: "ok" };
}

export function LifeSection({ citizen: c }: { citizen: Citizen }) {
  const cs = useWorldStore((s) => s.citizens);
  const places = useWorldStore((s) => s.places) as PlaceDTO[];
  const chat = useWorldStore((s) => s.chat);
  const tick = useWorldStore((s) => s.tick);
  const st = status(c, tick);
  const work = c.workplace != null ? places.find((p) => p.id === c.workplace)?.name ?? `Place #${c.workplace}` : "Unemployed";
  const lines = useMemo(() => chat.filter((m) => m.from === c.id || m.to === c.id).slice(-3), [chat, c.id]);
  const killer = c.killed_by != null ? nameOf(cs, c.killed_by) : null;
  return (
    <section className="life-section" aria-label={`Life of ${c.name}`}>
      <h3>Life</h3>
      <span className={`life-pill ${st.cls}`} title="Current condition. Untreated wounds are fatal at their deadline.">{st.label}</span>
      {!c.alive && <p className="life-death" title="Cause of death as recorded by the simulation.">Died of {humanise(c.death_cause ?? "unknown causes").toLowerCase()}{killer ? ` · killed by ${killer}` : ""}.</p>}
      <div className="life-bars">
        <LifeBar label="Hunger" value={c.hunger} tip={TIP.hunger} invert />
        <LifeBar label="Thirst" value={c.thirst} tip={TIP.thirst} invert />
        <LifeBar label="Energy" value={c.energy} tip={TIP.energy} />
        <LifeBar label="Heat" value={c.heat ?? 600} tip={TIP.heat} band={[500, 700]} />
        <LifeBar label="Stress" value={c.stress ?? 0} tip={TIP.stress} invert />
        <LifeBar label="Health" value={c.health} tip={TIP.health} />
        <LifeBar label="Reputation" value={c.reputation ?? 500} tip={TIP.reputation} />
      </div>
      <dl className="life-facts">
        <div title="Spendable credits. With no money a starving citizen cannot buy food."><dt>Credits</dt><dd>{c.credits}</dd></div>
        <div title="Money owed from loans."><dt>Debt</dt><dd>{c.debt ?? 0}</dd></div>
        <div title="Skill level; higher skill earns more at work."><dt>Skill</dt><dd>{c.skill ?? 0}</dd></div>
        <div title="Where this citizen works."><dt>Workplace</dt><dd>{work}</dd></div>
        <div title="What the citizen is doing right now."><dt>Activity</dt><dd>{humanise(c.purpose ?? c.decision?.purpose)}</dd></div>
      </dl>
      {c.thought && <p className="life-thought" title="Latest inner thought generated for this citizen."><small>thinking</small><em>“{c.thought}”</em></p>}
      <div className="life-chat" aria-label="Recent conversation">
        {lines.length === 0 ? <p className="muted">No conversations yet.</p> : lines.map((m) => (
          <p key={m.id}><b>{nameOf(cs, m.from)}</b> → {nameOf(cs, m.to)}: {m.text} <SourceBadge source={m.source} /></p>
        ))}
      </div>
    </section>
  );
}
