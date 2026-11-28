import useRunStore, { stepsTaken } from '../stores/runStore';
import useServiceStore from '../stores/serviceStore';
import useRecordStore from '../stores/recordStore';
import useSweepStore from '../stores/sweepStore';
import { IntInput } from './fields';
import RecordPanel from './RecordPanel';
import SessionControls from './session/SessionControls';

const SPEEDS = [1, 2, 5, 10, 20];

function statusText({ history, display, ended, busy, playing, pausing, lastRun }) {
  if (!history.length) return busy ? 'Starting…' : 'Not started. Step or Run to begin.';
  const last = history[history.length - 1].step;
  const where = display && !display.latest ? `Viewing step ${display.step} of ${last}` : last < 0 ? 'Live at the start' : `Live after step ${last}`;
  const tail = ended ? ' · ended' : pausing ? ' · pausing' : playing ? ' · playing' : '';
  const run = lastRun ? ` · ran ${lastRun.steps_run} step${lastRun.steps_run === 1 ? '' : 's'}` : '';
  return `${where}${run}${tail}`;
}

const TRANSPORT = {
  websocket: ['live stream', 'Steps stream over the WebSocket at /api/live, which holds the diagram and state.'],
  rest: ['HTTP', 'Each step is a request to /api/step carrying the diagram and state (the live stream could not be opened).'],
};

export default function RunBar() {
  const seed = useRunStore((s) => s.seed);
  const speed = useRunStore((s) => s.speed);
  const runSteps = useRunStore((s) => s.runSteps);
  const runs = useRunStore((s) => s.runs);
  const busy = useRunStore((s) => s.busy);
  const playing = useRunStore((s) => s.playing);
  const pausing = useRunStore((s) => s.pausing);
  const ended = useRunStore((s) => s.ended);
  const history = useRunStore((s) => s.history);
  const display = useRunStore((s) => s.display);
  const lastRun = useRunStore((s) => s.lastRun);
  const pending = useRunStore((s) => s.pending);
  const error = useRunStore((s) => s.error);
  const transport = useRunStore((s) => s.transport);
  const liveNote = useRunStore((s) => s.liveNote);
  const source = useRunStore((s) => s.source);
  const taken = useRunStore(stepsTaken);
  const sweepBusy = useSweepStore((s) => s.status === 'busy');
  const recordOpen = useRecordStore((s) => s.open);
  const actions = useRunStore.getState();
  const down = useServiceStore((s) => s.status === 'down');
  const lastStep = history.length ? history[history.length - 1].step : null;
  const canRecord = taken > 0 && !playing && !busy && (source === 'live' || source === 'run');
  const runLabel = runs > 1 ? `Run ${runs} runs of` : 'Run';

  return (
    <div className="runbar" data-testid="runbar">
      <label className="runbar__group" title="The seed for every random draw in the run. Changing it resets the run.">
        <span className="runbar__label">Seed</span>
        <IntInput value={seed} min={0} onChange={(v) => actions.setSeed(v ?? 0)} testid="seed" className="runbar__num" />
      </label>
      <div className="runbar__group">
        <button type="button" className="btn" onClick={actions.restart} disabled={busy || down} data-testid="reset"
                title="Start the run again from the initial state">Reset</button>
        <button type="button" className="btn btn--primary" onClick={actions.step} disabled={busy || playing || ended || down} data-testid="step"
                title="Run one step with the queued inputs">Step</button>
        {playing
          ? <button type="button" className="btn btn--on" onClick={actions.pause} disabled={pausing} data-testid="pause">{pausing ? 'Pausing…' : 'Pause'}</button>
          : <button type="button" className="btn" onClick={actions.play} disabled={busy || ended || down} data-testid="play">Play</button>}
        <select className="field__input runbar__speed" value={speed} onChange={(e) => actions.setSpeed(Number(e.target.value))}
                aria-label="Play speed" data-testid="speed">
          {SPEEDS.map((v) => <option key={v} value={v}>{v} step{v === 1 ? '' : 's'}/s</option>)}
        </select>
      </div>
      <div className="runbar__group" title="Run from the initial state through the service and load every step for the scrubber. With more than one run, the runs use seeds seed, seed + 1, and so on, and their lines are overlaid.">
        <button type="button" className="btn" onClick={() => (runs > 1 ? useSweepStore.getState().run({}) : actions.runN())}
                disabled={busy || playing || down || sweepBusy} data-testid="run-n">{runLabel}</button>
        <IntInput value={runSteps} min={1} onChange={(v) => v && actions.setRunSteps(v)} testid="run-steps" className="runbar__num" />
        <span className="runbar__label">steps,</span>
        <IntInput value={runs} min={1} onChange={(v) => v && actions.setRuns(v)} testid="runs" className="runbar__num runbar__num--short" />
        <span className="runbar__label">run{runs === 1 ? '' : 's'}</span>
      </div>
      <div className="runbar__group runbar__anchor">
        <button type="button" className={`btn ${recordOpen ? 'btn--on' : ''}`} disabled={!canRecord && !recordOpen} data-testid="save-recording"
                onClick={() => (recordOpen ? useRecordStore.getState().close() : useRecordStore.getState().openPanel())}
                title={canRecord ? 'Make a recording of this run: a file, a share link, or a replay' : 'Step, play or run first; pause before recording'}>
          Save recording
        </button>
        <RecordPanel />
      </div>
      <div className="runbar__status" data-testid="run-status" data-step={lastStep ?? ''} data-ended={ended ? 'true' : 'false'}
           data-transport={transport ?? ''}>
        {statusText({ history, display, ended, busy, playing, pausing, lastRun })}
        {transport && source === 'live' && <span className="muted" title={TRANSPORT[transport][1]}> · {TRANSPORT[transport][0]}</span>}
        {liveNote && <span className="runbar__note"> · {liveNote}</span>}
        {error && <span className="runbar__error"> · {error.message}</span>}
      </div>
      {pending.length > 0 && (
        <div className="runbar__pending" data-testid="pending">
          <span className="runbar__label">Next step:</span>
          {pending.map((a, i) => (
            <button key={`${a.action}:${a.node || a.register}`} type="button" className="chip" onClick={() => actions.unqueue(i)} title="Remove from the next step">
              {a.action === 'click' ? `click ${a.node}` : `set ${a.register} = ${a.value}`} &times;
            </button>
          ))}
          {playing && transport === 'websocket' && <span className="runbar__label">Sent with the next Step: played steps take no inputs.</span>}
        </div>
      )}
      <SessionControls />
    </div>
  );
}
