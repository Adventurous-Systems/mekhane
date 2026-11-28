import { useMemo } from 'react';
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import useSweepStore from '../stores/sweepStore';
import { ENSEMBLE, rampFor } from '../lib/sweep';

const MAX_TOOLTIP_ROWS = 10;

const describeParams = (params, names) => names.map((n) => `${n} ${params?.[n]}`).join(', ');

/** Each run's colour: by the value of the chosen grid parameter, or one colour for seed-only runs. */
function useColours(result, colourBy) {
  return useMemo(() => {
    if (!result) return { byRun: new Map(), legend: null };
    if (!colourBy) {
      const byRun = new Map(result.runs.map((r) => [r.index, ENSEMBLE]));
      return { byRun, legend: { kind: 'ensemble' } };
    }
    const values = [...new Set(result.runs.map((r) => r.params?.[colourBy]))].filter(Number.isInteger).sort((a, b) => a - b);
    const ramp = rampFor(values);
    const byRun = new Map(result.runs.map((r) => [r.index, ramp.colours.get(r.params?.[colourBy]) || ENSEMBLE]));
    return { byRun, legend: { kind: ramp.continuous ? 'continuous' : 'ordinal', values, ramp } };
  }, [result, colourBy]);
}

function Legend({ legend, colourBy, result }) {
  if (!legend) return null;
  if (legend.kind === 'ensemble') {
    const seeds = result.runs.map((r) => r.seed);
    return (
      <div className="chart__legend" data-testid="sweep-legend">
        <span className="legend-item"><span className="legend-item__key" style={{ background: ENSEMBLE }} />
          {result.runs.length} runs, one line each, seeds {Math.min(...seeds)} to {Math.max(...seeds)}</span>
      </div>
    );
  }
  if (legend.kind === 'continuous') {
    const { values, ramp } = legend;
    return (
      <div className="chart__legend" data-testid="sweep-legend">
        <span className="legend-item">
          <span className="mono">{colourBy}</span>
          <span>{values[0]}</span>
          <span className="legend-ramp" style={{ background: `linear-gradient(90deg, ${ramp.from}, ${ramp.to})` }} aria-hidden="true" />
          <span>{values[values.length - 1]}</span>
          <span className="muted">({values.length} values; the table gives each run&rsquo;s)</span>
        </span>
      </div>
    );
  }
  return (
    <div className="chart__legend" data-testid="sweep-legend">
      <span className="legend-item mono">{colourBy}</span>
      {legend.values.map((v) => (
        <span key={v} className="legend-item" data-testid="sweep-legend-item">
          <span className="legend-item__key" style={{ background: legend.ramp.colours.get(v) }} />
          {v}
        </span>
      ))}
    </div>
  );
}

function SweepTooltip({ active, payload, label, runsByKey, names }) {
  if (!active || !payload?.length) return null;
  const rows = payload.filter((p) => p.value !== undefined && p.value !== null);
  return (
    <div className="sweep-tip">
      <div className="sweep-tip__head">{Number(label) < 0 ? 'Start' : `After step ${label}`}</div>
      {rows.slice(0, MAX_TOOLTIP_ROWS).map((p) => {
        const run = runsByKey.get(p.dataKey);
        return (
          <div key={p.dataKey} className="sweep-tip__row">
            <span className="legend-item__key" style={{ background: p.stroke }} />
            <span>{names.length ? describeParams(run?.params, names) : `seed ${run?.seed}`}{names.length && runsByKey.size > 1 ? ` · seed ${run?.seed}` : ''}</span>
            <span className="num">{p.value}</span>
          </div>
        );
      })}
      {rows.length > MAX_TOOLTIP_ROWS && <div className="muted">and {rows.length - MAX_TOOLTIP_ROWS} more runs</div>}
    </div>
  );
}

/** A sweep's results: one line per run for one pool or register, and a table of final values. */
export default function SweepView() {
  const status = useSweepStore((s) => s.status);
  const error = useSweepStore((s) => s.error);
  const result = useSweepStore((s) => s.result);
  const seriesId = useSweepStore((s) => s.series);
  const colourBy = useSweepStore((s) => s.colourBy);
  const actions = useSweepStore.getState();
  const { byRun, legend } = useColours(result, colourBy);
  const names = result ? Object.keys(result.grid) : [];

  const rows = useMemo(() => {
    if (!result || !seriesId) return [];
    const longest = Math.max(0, ...result.runs.map((r) => r.series?.[seriesId]?.length || 0));
    return Array.from({ length: longest }, (_, k) => {
      const row = { step: k - 1 };
      for (const r of result.runs) {
        const v = r.series?.[seriesId]?.[k];
        if (v !== undefined) row[`r${r.index}`] = v;
      }
      return row;
    });
  }, [result, seriesId]);
  const runsByKey = useMemo(() => new Map((result?.runs || []).map((r) => [`r${r.index}`, r])), [result]);

  if (status === 'busy') return <p className="muted pad" data-testid="sweep-status" data-status="busy">Running the sweep on the service…</p>;
  if (status === 'error') {
    return (
      <div className="pad" data-testid="sweep-status" data-status="error">
        <p className="field__note field__note--bad">The sweep did not run: {error}</p>
        <button type="button" className="btn btn--small" onClick={actions.clear}>Close</button>
      </div>
    );
  }
  if (!result) return null;
  const many = result.runs.length > 20;
  const finalOf = (r, id) => { const list = r.series?.[id]; return list?.length ? list[list.length - 1] : ''; };

  return (
    <div className="sweep" data-testid="sweep-view" data-runs={result.runs.length}>
      <div className="sweep__bar">
        <span className="field__note">
          {result.runs.length} run{result.runs.length === 1 ? '' : 's'} of up to {result.steps} steps from seed {result.seed}
          {names.length ? `, sweeping ${names.map((n) => `${n} over ${result.grid[n].join(', ')}`).join(' and ')}` : ''}.
        </span>
        <label className="runbar__group">
          <span className="runbar__label">Plot</span>
          <select className="field__input runbar__speed" value={seriesId || ''} onChange={(e) => actions.setSeries(e.target.value)} data-testid="sweep-series">
            {result.ids.map((id) => <option key={id} value={id}>{id}</option>)}
          </select>
        </label>
        {names.length > 1 && (
          <label className="runbar__group">
            <span className="runbar__label">Colour by</span>
            <select className="field__input runbar__speed" value={colourBy || ''} onChange={(e) => actions.setColourBy(e.target.value)} data-testid="sweep-colour-by">
              {names.map((n) => <option key={n} value={n}>{n}</option>)}
            </select>
          </label>
        )}
        <button type="button" className="btn btn--small" onClick={actions.clear} data-testid="sweep-close" title="Forget the sweep and show the single run">Close</button>
      </div>
      <div className="sweep__body">
        <div className="chart">
          <Legend legend={legend} colourBy={colourBy} result={result} />
          <div className="chart__plot" data-testid="sweep-chart" data-lines={result.runs.length} data-points={rows.length}>
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={rows} margin={{ top: 8, right: 18, bottom: 0, left: 0 }}>
                <CartesianGrid stroke="#e7e7e7" vertical={false} />
                <XAxis dataKey="step" type="number" domain={['dataMin', 'dataMax']} allowDecimals={false}
                       tick={{ fill: '#666666', fontSize: 11 }} stroke="#c2c2c2" tickLine={false} />
                <YAxis allowDecimals={false} width={48} tick={{ fill: '#666666', fontSize: 11 }} stroke="#c2c2c2" tickLine={false} />
                <Tooltip isAnimationActive={false} content={<SweepTooltip runsByKey={runsByKey} names={names} />} />
                {result.runs.map((r) => (
                  <Line key={r.index} type="linear" dataKey={`r${r.index}`} stroke={byRun.get(r.index)} strokeWidth={many ? 1.25 : 2}
                        strokeOpacity={many ? 0.6 : 1} dot={false} activeDot={{ r: 4, strokeWidth: 2, stroke: '#ffffff' }} isAnimationActive={false} />
                ))}
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>
        <div className="table-wrap sweep__table">
          <table className="data-table" data-testid="sweep-table">
            <thead>
              <tr>
                <th>Run</th><th>Seed</th>
                {names.map((n) => <th key={n} className="mono">{n}</th>)}
                <th>Steps</th><th>Violations</th>
                {result.ids.map((id) => <th key={id} className="mono">{id} final</th>)}
              </tr>
            </thead>
            <tbody>
              {result.runs.map((r) => (
                <tr key={r.index} data-testid="sweep-row">
                  <td className="num"><span className="legend-item__key" style={{ background: byRun.get(r.index) }} /> {r.index}</td>
                  <td className="num">{r.seed}</td>
                  {names.map((n) => <td key={n} className="num">{r.params?.[n]}</td>)}
                  <td className="num">{r.steps_run}</td>
                  <td className="num">{Array.isArray(r.violations) ? r.violations.length : r.violations}</td>
                  {result.ids.map((id) => <td key={id} className={`num ${id === seriesId ? 'data-table__cell--on' : ''}`}>{finalOf(r, id)}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
