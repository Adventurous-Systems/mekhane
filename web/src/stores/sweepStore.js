import { create } from 'zustand';
import { api } from '../lib/api';
import { sweepSize } from '../lib/sweep';
import useDiagramStore, { currentDiagram } from './diagramStore';
import useRunStore from './runStore';
import useServiceStore from './serviceStore';

/**
 * Batch runs and parameter sweeps through POST /api/sweep. `runs` comes from the run bar; the grid
 * from the parameters switched to a sweep in the parameter panel. An empty grid gives `runs` runs
 * with seeds seed, seed + 1, and so on (Q16).
 */
const useSweepStore = create((set, get) => ({
  status: 'idle', // idle | busy | done | error
  error: null,
  result: null, // {runs, grid, steps, seed, runsPerPoint, ids}
  show: false, // the results panel shows the sweep instead of the single run
  series: null, // the pool or register plotted
  colourBy: null, // the grid parameter that colours the lines
  token: 0,

  run: async (grid) => {
    if (get().status === 'busy') return;
    const { seed, runSteps: steps, runs } = useRunStore.getState();
    const size = sweepSize(grid, runs, steps);
    if (size.problem) { set({ status: 'error', error: size.problem, show: true }); return; }
    const diagram = currentDiagram();
    const params = { ...diagram.params };
    for (const name of Object.keys(grid)) delete params[name];
    const token = get().token + 1;
    set({ status: 'busy', error: null, token, show: true });
    useDiagramStore.getState().clearRunErrors();
    try {
      const res = await api('/api/sweep', { diagram, steps, seed, runs, grid, params });
      if (get().token !== token) return;
      const list = Array.isArray(res.runs) ? res.runs : [];
      const ids = [...new Set(list.flatMap((r) => Object.keys(r.series || {})))].sort();
      const keepSeries = ids.includes(get().series) ? get().series : ids[0] ?? null;
      const gridNames = Object.keys(grid);
      set({
        status: 'done',
        result: { runs: list, grid, steps, seed, runsPerPoint: runs, ids },
        series: keepSeries,
        colourBy: gridNames.includes(get().colourBy) ? get().colourBy : gridNames[0] ?? null,
      });
    } catch (e) {
      if (get().token !== token) return;
      if (e.unreachable) useServiceStore.getState().suspect();
      if (e.errors?.length) useDiagramStore.getState().setRunErrors(e.errors, diagram);
      set({ status: 'error', error: e.message });
    }
  },

  setShow: (show) => set({ show }),
  setSeries: (series) => set({ series }),
  setColourBy: (colourBy) => set({ colourBy }),
  clear: () => set((s) => ({ status: 'idle', error: null, result: null, show: false, token: s.token + 1 })),
}));

// A sweep belongs to the diagram it ran on; editing the diagram clears it.
useDiagramStore.subscribe((s, prev) => {
  if (s.revision === prev.revision) return;
  const sweep = useSweepStore.getState();
  if (sweep.result || sweep.status !== 'idle') sweep.clear();
});

export default useSweepStore;
