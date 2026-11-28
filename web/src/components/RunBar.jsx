import useRunStore from '../stores/runStore';
import useServiceStore from '../stores/serviceStore';
import { IntInput } from './fields';

const SPEEDS = [1, 2, 5, 10, 20];

function statusText({ history, display, ended, busy, playing, lastRun }) {
  if (!history.length) return busy ? 'Starting…' : 'Not started. Step or Run to begin.';
  const last = history[history.length - 1].step;
  const where = display && !display.latest ? `Viewing step ${display.step} of ${last}` : last < 0 ? 'Live at the start' : `Live after step ${last}`;
  const tail = ended ? ' · ended' : playing ? ' · playing' : '';
  const run = lastRun ? ` · ran ${lastRun.steps_run} step${lastRun.steps_run === 1 ? '' : 's'}` : '';
  return `${where}${run}${tail}`;
}

export default function RunBar() {
  const seed = useRunStore((s) => s.seed);
  const speed = useRunStore((s) => s.speed);
  const runSteps = useRunStore((s) => s.runSteps);
  const busy = useRunStore((s) => s.busy);
  const playing = useRunStore((s) => s.playing);
  const ended = useRunStore((s) => s.ended);
  const history = useRunStore((s) => s.history);
  const display = useRunStore((s) => s.display);
  const lastRun = useRunStore((s) => s.lastRun);
  const pending = useRunStore((s) => s.pending);
  const error = useRunStore((s) => s.error);
  const actions = useRunStore.getState();
  const down = useServiceStore((s) => s.status === 'down');
  const lastStep = history.length ? history[history.length - 1].step : null;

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
                title="Run one step">Step</button>
        {playing
          ? <button type="button" className="btn btn--on" onClick={actions.pause} data-testid="pause">Pause</button>
          : <button type="button" className="btn" onClick={actions.play} disabled={busy || ended || down} data-testid="play">Play</button>}
        <select className="field__input runbar__speed" value={speed} onChange={(e) => actions.setSpeed(Number(e.target.value))}
                aria-label="Play speed" data-testid="speed">
          {SPEEDS.map((v) => <option key={v} value={v}>{v} step{v === 1 ? '' : 's'}/s</option>)}
        </select>
      </div>
      <div className="runbar__group" title="Run from the initial state through the service and load every step for the scrubber">
        <button type="button" className="btn" onClick={actions.runN} disabled={busy || playing || down} data-testid="run-n">Run</button>
        <IntInput value={runSteps} min={1} onChange={(v) => v && actions.setRunSteps(v)} testid="run-steps" className="runbar__num" />
        <span className="runbar__label">steps</span>
      </div>
      <div className="runbar__status" data-testid="run-status" data-step={lastStep ?? ''} data-ended={ended ? 'true' : 'false'}>
        {statusText({ history, display, ended, busy, playing, lastRun })}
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
        </div>
      )}
    </div>
  );
}
