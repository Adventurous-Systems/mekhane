import { create } from 'zustand';
import { api } from '../lib/api';
import { activityOf } from '../lib/activity';
import useDiagramStore, { currentDiagram } from './diagramStore';
import useServiceStore from './serviceStore';

const MAX_RUN_STEPS = 10000;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const stateEntry = (ev, fallbackStep, fallbackState) => ({
  step: ev ? ev.step : fallbackStep,
  amounts: (ev ? ev.amounts : fallbackState?.amounts) || {},
  registers: (ev ? ev.registers : fallbackState?.registers) || {},
});

/** What the canvas shows: the state at the scrubber position and what moved in that step. */
function withDisplay(s) {
  if (!s.history.length) return { ...s, display: null };
  const index = s.viewIndex == null ? s.history.length - 1 : Math.min(s.viewIndex, s.history.length - 1);
  const h = s.history[index];
  const events = s.eventsByStep[h.step] || [];
  const nodesById = Object.fromEntries(useDiagramStore.getState().nodes.map((n) => [n.id, n]));
  const { flows, fired } = activityOf(h.step, events, s.eventsByStep[h.step - 1], s.inputsByStep[h.step], nodesById);
  return {
    ...s,
    display: {
      index, step: h.step, amounts: h.amounts, registers: h.registers, flows, fired, events,
      latest: index === s.history.length - 1,
    },
  };
}

const CLEARED = {
  state: null, header: null, history: [], eventsByStep: {}, inputsByStep: {}, viewIndex: null,
  pending: [], ended: false, error: null, lastRun: null, display: null,
};

/**
 * The live run. The service is stateless, so the browser holds the state and sends it back with each
 * step, and keeps the history of state events for the chart and the scrubber.
 */
const useRunStore = create((set, get) => {
  const put = (patch) => set((s) => withDisplay({ ...s, ...(typeof patch === 'function' ? patch(s) : patch) }));

  const fail = (e, diagram, token) => {
    if (get().token !== token) return;
    if (e.unreachable) useServiceStore.getState().suspect();
    if (e.errors?.length) useDiagramStore.getState().setRunErrors(e.errors, diagram);
    put({ error: { message: e.message, status: e.status, unreachable: e.unreachable }, busy: false, playing: false });
  };

  /** POST /api/init and load the step -1 state. Leaves `busy` as it is. */
  const init = async (diagram, token) => {
    const res = await api('/api/init', { diagram, seed: get().seed, params: {} });
    if (get().token !== token) return false;
    const events = Array.isArray(res.events) ? res.events : [];
    const stateEv = events.find((e) => e.kind === 'state');
    put({
      state: res.state, header: res.header ?? null,
      history: [stateEntry(stateEv, -1, res.state)],
      eventsByStep: { '-1': events.filter((e) => e.kind !== 'state') },
      inputsByStep: {}, viewIndex: null, ended: !!res.state?.ended, lastRun: null,
    });
    return true;
  };

  return {
    ...CLEARED,
    seed: 0,
    speed: 2, // steps per second
    runSteps: 20,
    busy: false,
    playing: false,
    playId: 0,
    token: 0,

    setSeed: (seed) => { get().reset(); set({ seed }); },
    setSpeed: (speed) => set({ speed }),
    setRunSteps: (runSteps) => set({ runSteps: Math.max(1, Math.min(MAX_RUN_STEPS, runSteps)) }),

    /** Forget the run. Any request still in flight is ignored when it returns. */
    reset: () => {
      set((s) => ({ ...CLEARED, token: s.token + 1, busy: false, playing: false }));
      useDiagramStore.getState().clearRunErrors();
    },

    /** Reset, then POST /api/init so the run is live at step 0. */
    restart: async () => {
      get().reset();
      const token = get().token;
      const diagram = currentDiagram();
      set({ busy: true });
      try {
        await init(diagram, token);
        if (get().token === token) set({ busy: false });
      } catch (e) { fail(e, diagram, token); }
    },

    step: async () => {
      if (get().busy || get().ended) return false;
      const token = get().token;
      const diagram = currentDiagram();
      set({ busy: true, error: null });
      useDiagramStore.getState().clearRunErrors();
      try {
        if (!get().state && !(await init(diagram, token))) return false;
        const { state, pending } = get();
        const res = await api('/api/step', { diagram, state, params: {}, inputs: pending });
        if (get().token !== token) return false;
        const events = Array.isArray(res.events) ? res.events : [];
        const stepNo = state.step;
        const stateEv = events.find((e) => e.kind === 'state');
        const ended = !!res.state?.ended || events.some((e) => e.kind === 'end');
        put((s) => ({
          state: res.state,
          history: [...s.history, stateEntry(stateEv, stepNo, res.state)],
          eventsByStep: { ...s.eventsByStep, [stepNo]: events.filter((e) => e.kind !== 'state') },
          inputsByStep: { ...s.inputsByStep, [stepNo]: pending },
          pending: [], viewIndex: null, ended, busy: false,
        }));
        return true;
      } catch (e) {
        fail(e, diagram, token);
        return false;
      }
    },

    play: async () => {
      if (get().playing || get().ended) return;
      const playId = get().playId + 1;
      set({ playing: true, playId });
      const going = () => get().playing && get().playId === playId;
      while (going()) {
        const ok = await get().step();
        if (!ok || get().ended || !going()) break;
        await sleep(1000 / get().speed);
      }
      if (get().playId === playId) set({ playing: false });
    },
    pause: () => set({ playing: false }),

    /** POST /api/run from the initial state and load every step into the history. */
    runN: async () => {
      if (get().busy) return;
      get().reset();
      const token = get().token;
      const diagram = currentDiagram();
      const { seed, runSteps } = get();
      set({ busy: true });
      try {
        const res = await api('/api/run', { diagram, steps: runSteps, seed, params: {}, inputs: {}, halt_on_violation: false });
        if (get().token !== token) return;
        const history = [];
        const eventsByStep = {};
        for (const e of Array.isArray(res.events) ? res.events : []) {
          if (e.kind === 'header') continue;
          if (e.kind === 'state') history.push(stateEntry(e));
          else (eventsByStep[e.step] ||= []).push(e);
        }
        history.sort((a, b) => a.step - b.step);
        const final = res.final_state ?? null;
        put({
          state: final, header: res.header ?? null, history, eventsByStep, inputsByStep: {}, viewIndex: null,
          ended: !final || !!final.ended || Object.values(eventsByStep).some((l) => l.some((e) => e.kind === 'end')),
          lastRun: { trace_hash: res.trace_hash, steps_run: res.steps_run }, busy: false,
        });
      } catch (e) { fail(e, diagram, token); }
    },

    setView: (index) => put((s) => ({ viewIndex: index >= s.history.length - 1 ? null : Math.max(0, index) })),

    // ------------------------------------------------------------ inputs for the next step
    toggleClick: (node) => {
      if (!get().state || get().ended) return;
      set((s) => {
        const has = s.pending.some((a) => a.action === 'click' && a.node === node);
        return { pending: has ? s.pending.filter((a) => !(a.action === 'click' && a.node === node)) : [...s.pending, { action: 'click', node }] };
      });
    },
    setRegister: (register, value) => {
      if (!get().state || get().ended) return;
      set((s) => ({ pending: [...s.pending.filter((a) => !(a.action === 'set' && a.register === register)), { action: 'set', register, value }] }));
    },
    unqueue: (index) => set((s) => ({ pending: s.pending.filter((_, i) => i !== index) })),
  };
});

// Editing the diagram resets the live run.
useDiagramStore.subscribe((s, prev) => { if (s.revision !== prev.revision) useRunStore.getState().reset(); });

export default useRunStore;
