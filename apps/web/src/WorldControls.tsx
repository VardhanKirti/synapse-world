interface SpeedProps {
  paused: boolean;
  speed: number;
  onPause: () => void;
  onSpeed: (speed: number) => void;
}

export function PlaybackControls({paused,speed,onPause,onSpeed}: SpeedProps) {
  return <>
    <button className="play-button" onClick={onPause} aria-label={paused?"Resume simulation":"Pause simulation"}>{paused?"▶":"Ⅱ"}</button>
    <select aria-label="Simulation speed" value={speed} onChange={e=>onSpeed(+e.target.value)}>
      {[1,5,10].map(value=><option key={value} value={value}>{value}×</option>)}
    </select>
  </>;
}

interface TimelineProps {
  checkpoints: number[];
  labels: Record<number,string>;
  tick: number;
  name: string;
  preview: boolean;
  playing: boolean;
  busy: boolean;
  onTick: (tick: number) => void;
  onName: (name: string) => void;
  onPin: () => void;
  onPreview: () => void;
  onPlay: () => void;
  onBranch: () => void;
}

export function TimelineControls(props: TimelineProps) {
  const disabled = props.tick < 0;
  return <>
    <div className="sheet-form timeline-form">
      <div className="field">
        <label htmlFor="checkpoint-select">Saved checkpoints ({props.checkpoints.length})</label>
        <select id="checkpoint-select" value={props.tick} onChange={e=>props.onTick(+e.target.value)}>
          <option value={-1}>Select a saved tick</option>
          {props.checkpoints.map(tick=><option key={tick} value={tick}>Tick {tick}{props.labels[tick]?` · ${props.labels[tick]}`:""}</option>)}
        </select>
      </div>
      <div className="field">
        <label htmlFor="checkpoint-name">Checkpoint name</label>
        <input id="checkpoint-name" value={props.name} maxLength={60} onChange={e=>props.onName(e.target.value)} placeholder="e.g. First election"/>
      </div>
      <button disabled={props.busy||disabled||!props.name.trim()} onClick={props.onPin}>Keep checkpoint</button>
    </div>
    <div className="timeline-actions"><button disabled={disabled} onClick={props.onPreview}>{props.preview?"Return live":"Preview checkpoint"}</button>
      <button disabled={!props.checkpoints.length} onClick={props.onPlay}>{props.playing?"Pause playback":"Play checkpoints"}</button>
      <button className="primary" disabled={disabled||props.busy} onClick={props.onBranch}>Branch timeline</button>
    </div>
    <p className="muted">Named checkpoints stay available beyond routine retention. Playback follows saved ticks; branching restores the chosen simulation state.</p>
  </>;
}
