import { create } from 'zustand';
import { api, ApiError, normaliseErrors } from '../lib/api';
import { openLive } from '../lib/live';
import { activityOf } from '../lib/activity';
import { itemFields } from '../lib/recording';
import useDiagramStore, { currentDiagram } from './diagramStore';
import useServiceStore from './serviceStore';
import useSessionStore from './sessionStore';

const MAX_RUN_STEPS = 10000;
const MAX_RUNS = 500;
const PAUSE_TIMEOUT_MS = 4000;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const stateEntry = (ev, fallbackStep, fallbackState) => ({
  step: ev ? ev.step : fallbackStep,
  amounts: (ev ? ev.amounts : fallbackState?.amounts) || {},
  registers: (ev ? ev.registers : fallbackState?.registers) || {},
  ...itemFields(ev),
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
      index, step: h.step, amounts: h.amounts, registers: h.registers, held: h.held, queued: h.queued, flows, fired, events,
      latest: index === s.history.length - 1,
    },
  };
}

const CLEARED = {
  state: null, header: null, history: [], eventsByStep: {}, inputsByStep: {}, viewIndex: null,
  pending: [], ended: false, error: null, lastRun: null, display: null,
  source: null, // live | run | replay: where the history came from
  transport: null, // websocket | rest: how a live run talks to the service
  liveNote: null,
  pausing: false,
};

/** Steps taken so far: every state in the history after the initial one. */
export const stepsTaken = (s) => s.history.filter((h) => h.step >= 0).length;

/**
 * The live run. Play and Step use the WebSocket at /api/live when it opens: it holds the compiled
 * diagram and the state, so nothing is resent per step. When the socket cannot be opened, the run
 * uses the stateless endpoints instead, and the browser sends the state back with each step. Either
 * way the browser keeps the history of state events for the chart and the scrubber, and the inputs
 * sent with each step, which a recording needs.
 */
const useRunStore = create((set, get) => {
  const put = (patch) => set((s) => withDisplay({ ...s, ...(typeof patch === 'function' ? patch(s) : patch) }));
  const nextStep = () => get().state?.step ?? 0;
  const log = (action, fields, step = nextStep()) => useSessionStore.getState().log(action, step, fields);

  const fail = (e, diagram, token) => {
    if (get().token !== token) return;
    if (e.unreachable) useServiceStore.getState().suspect();
    if (e.errors?.length) useDiagramStore.getState().setRunErrors(e.errors, diagram);
    put({ error: { message: e.message, status: e.status, unreachable: e.unreachable }, busy: false, playing: false, pausing: false });
  };

  // ---------------------------------------------------------------- applying results

  const loadInitial = (res, transport) => {
    const events = Array.isArray(res.events) ? res.events : [];
    const stateEv = events.find((e) => e.kind === 'state');
    put({
      state: res.state, header: res.header ?? null,
      history: [stateEntry(stateEv, -1, res.state)],
      eventsByStep: { '-1': events.filter((e) => e.kind !== 'state') },
      inputsByStep: {}, viewIndex: null, ended: !!res.state?.ended, lastRun: null,
      source: 'live', transport, liveNote: null,
    });
  };

  /** One step's answer, from /api/step or a `step` message; `inputs` are the actions sent with it. */
  const applyStep = (res, inputs) => {
    const events = Array.isArray(res.events) ? res.events : [];
    const stateEv = events.find((e) => e.kind === 'state');
    const stepNo = stateEv ? stateEv.step : (res.state?.step ?? 1) - 1;
    const ended = !!res.state?.ended || events.some((e) => e.kind === 'end');
    put((s) => ({
      state: res.state,
      history: [...s.history, stateEntry(stateEv, stepNo, res.state)],
      eventsByStep: { ...s.eventsByStep, [stepNo]: events.filter((e) => e.kind !== 'state') },
      inputsByStep: { ...s.inputsByStep, [stepNo]: inputs },
      pending: inputs.length ? s.pending.filter((a) => !inputs.includes(a)) : s.pending,
      viewIndex: null,
      ended,
      playing: ended ? false : s.playing,
    }));
  };

  // ---------------------------------------------------------------- the live stream

  let live = null; // {sock, token, waiting: {kind, resolve, reject, inputs} | null, resume}
  const liveFor = (token) => (live && live.token === token ? live : null);
  const send = (l, msg) => l.sock.send(JSON.stringify(msg));

  /** Send `msg` and wait for its answer; one request is outstanding at a time. */
  const request = (l, kind, msg, extra = {}) => new Promise((resolve, reject) => {
    l.waiting = { kind, resolve, reject, ...extra };
    try {
      send(l, msg);
    } catch {
      l.waiting = null;
      reject(new ApiError('The live stream is closed.', { unreachable: true }));
    }
  });
  const take = (l, kind = null) => {
    const w = l.waiting;
    if (!w || (kind && w.kind !== kind)) return null;
    l.waiting = null;
    return w;
  };

  const dropLive = () => {
    const l = live;
    live = null;
    if (!l) return;
    l.sock.onmessage = null;
    l.sock.onclose = null;
    try { l.sock.close(); } catch { /* already closed */ }
    const w = take(l);
    if (w) w.reject(new ApiError('The run was reset.'));
  };

  const sendPlay = (l) => send(l, {
    op: 'play',
    steps: Math.max(1, MAX_RUN_STEPS - stepsTaken(get())),
    interval_ms: Math.round(1000 / get().speed),
  });

  const onLiveMessage = (l, raw) => {
    if (live !== l) return;
    let d;
    try { d = JSON.parse(raw.data); } catch { return; }
    switch (d.type) {
      case 'started': {
        const w = take(l, 'start');
        if (w) w.resolve(d);
        break;
      }
      case 'step': {
        // Steps of a play carry no inputs: the service does not accept inputs for played steps.
        const w = take(l, 'step');
        applyStep(d, w ? w.inputs : []);
        if (w) w.resolve(true);
        break;
      }
      case 'paused':
        if (l.resume && get().playing) { l.resume = false; sendPlay(l); break; }
        set({ playing: false, pausing: false });
        break;
      case 'ended':
        put({ ended: true, playing: false, pausing: false });
        break;
      case 'error': {
        const errors = normaliseErrors(d);
        const message = errors.length === 1 ? errors[0].msg : `The live stream reported ${errors.length} errors.`;
        const err = new ApiError(message, { errors });
        const w = take(l);
        if (w) w.reject(err);
        else fail(err, currentDiagram(), l.token);
        break;
      }
      default:
        break;
    }
  };

  /** The socket went away by itself: carry on over HTTP from the state the browser holds. */
  const onLiveClose = (l) => {
    if (live !== l) return;
    live = null;
    const w = take(l);
    const wasPlaying = get().playing;
    if (get().state) {
      set({ transport: 'rest', liveNote: 'The live stream closed; the run carries on over HTTP, one request per step.', pausing: false });
    }
    if (w) w.reject(new ApiError('The live stream closed before it answered.', { unreachable: true }));
    if (wasPlaying && get().state && !get().ended) {
      const playId = get().playId + 1;
      set({ playing: true, playId });
      playRest(playId);
    }
  };

  /**
   * Start the run at step -1: over the live stream if it opens, else with POST /api/init. Returns
   * false when the run was reset meanwhile. Leaves `busy` as it is.
   */
  const begin = async (diagram, token) => {
    let sock = null;
    try { sock = await openLive(); } catch { sock = null; }
    if (get().token !== token) { try { sock?.close(); } catch { /* closed */ } return false; }
    if (sock) {
      const l = { sock, token, waiting: null, resume: false };
      live = l;
      sock.onmessage = (m) => onLiveMessage(l, m);
      sock.onclose = () => onLiveClose(l);
      try {
        const res = await request(l, 'start', { op: 'start', diagram, seed: get().seed, params: {} });
        if (get().token !== token) return false;
        loadInitial(res, 'websocket');
        return true;
      } catch (e) {
        if (live === l) dropLive();
        if (!e.unreachable || get().token !== token) throw e;
        // The socket opened but did not stay: fall through to the stateless endpoint.
      }
    }
    const res = await api('/api/init', { diagram, seed: get().seed, params: {} });
    if (get().token !== token) return false;
    loadInitial(res, 'rest');
    return true;
  };

  /** One step with the queued inputs, over whichever transport the run uses. */
  const doStep = async () => {
    if (get().busy || get().ended) return false;
    const token = get().token;
    const diagram = currentDiagram();
    set({ busy: true, error: null });
    useDiagramStore.getState().clearRunErrors();
    try {
      if (!get().state && !(await begin(diagram, token))) return false;
      if (get().ended) { set({ busy: false }); return false; }
      const { state, pending } = get();
      const l = liveFor(token);
      if (l) {
        await request(l, 'step', { op: 'step', inputs: pending }, { inputs: pending });
      } else {
        const res = await api('/api/step', { diagram, state, params: {}, inputs: pending });
        if (get().token !== token) return false;
        applyStep(res, pending);
      }
      if (get().token !== token) return false;
      set({ busy: false });
      return true;
    } catch (e) {
      fail(e, diagram, token);
      return false;
    }
  };

  /** Play over HTTP: one /api/step per tick, sending whatever inputs are queued. */
  const playRest = async (playId) => {
    const going = () => get().playing && get().playId === playId;
    while (going()) {
      const ok = await doStep();
      if (!ok || get().ended || !going()) break;
      await sleep(1000 / get().speed);
    }
    if (get().playId === playId) set({ playing: false });
  };

  return {
    ...CLEARED,
    seed: 0,
    speed: 2, // steps per second
    runSteps: 20,
    runs: 1,
    busy: false,
    playing: false,
    playId: 0,
    token: 0,

    setSeed: (seed) => { get().reset(); set({ seed }); },
    setSpeed: (speed) => {
      set({ speed });
      // A play in progress on the live stream picks up the new interval: pause, then play again.
      const l = liveFor(get().token);
      if (l && get().playing && !get().pausing) {
        l.resume = true;
        try { send(l, { op: 'pause' }); } catch { l.resume = false; }
      }
    },
    setRunSteps: (runSteps) => set({ runSteps: Math.max(1, Math.min(MAX_RUN_STEPS, runSteps)) }),
    setRuns: (runs) => set({ runs: Math.max(1, Math.min(MAX_RUNS, runs)) }),

    /** Forget the run. Any request still in flight is ignored when it returns. */
    reset: () => {
      dropLive();
      set((s) => ({ ...CLEARED, token: s.token + 1, busy: false, playing: false }));
      useDiagramStore.getState().clearRunErrors();
    },

    /** The Reset button: reset, then start the run again so it is live at step 0. */
    restart: async () => {
      log('reset', {}, 0);
      get().reset();
      const token = get().token;
      const diagram = currentDiagram();
      set({ busy: true });
      try {
        await begin(diagram, token);
        if (get().token === token) set({ busy: false });
      } catch (e) { fail(e, diagram, token); }
    },

    /** The Step button: one step with the queued inputs. */
    step: async () => {
      if (get().busy || get().ended || get().playing) return false;
      log('step', {});
      return doStep();
    },

    play: async () => {
      if (get().playing || get().ended || get().busy) return;
      log('play', {});
      const playId = get().playId + 1;
      set({ playing: true, playId, pausing: false });
      if (!get().state) {
        const token = get().token;
        const diagram = currentDiagram();
        set({ busy: true, error: null });
        try {
          if (!(await begin(diagram, token))) return;
          set({ busy: false });
        } catch (e) { fail(e, diagram, token); return; }
        if (!get().playing || get().playId !== playId || get().ended) { if (get().playId === playId) set({ playing: false }); return; }
      }
      const l = liveFor(get().token);
      if (l) {
        try { sendPlay(l); } catch { onLiveClose(l); }
        return;
      }
      await playRest(playId);
    },

    pause: () => {
      if (!get().playing) return;
      log('pause', {});
      const l = liveFor(get().token);
      if (!l) { set({ playing: false }); return; }
      // The play ends when the service answers `paused` (or `ended`).
      l.resume = false;
      set({ pausing: true });
      const playId = get().playId;
      try { send(l, { op: 'pause' }); } catch { set({ playing: false, pausing: false }); return; }
      setTimeout(() => { if (get().pausing && get().playId === playId) set({ playing: false, pausing: false }); }, PAUSE_TIMEOUT_MS);
    },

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
          lastRun: { trace_hash: res.trace_hash, steps_run: res.steps_run }, busy: false, source: 'run',
        });
      } catch (e) { fail(e, diagram, token); }
    },

    /** Replay mode: show a recorded trace. Nothing here talks to the service. */
    loadReplay: ({ header, history, eventsByStep, inputsByStep, traceHash }) => {
      get().reset();
      put({
        header, history, eventsByStep, inputsByStep: inputsByStep || {}, viewIndex: history.length > 1 ? 0 : null,
        lastRun: { trace_hash: traceHash, steps_run: history.filter((h) => h.step >= 0).length }, source: 'replay',
      });
    },

    setView: (index) => put((s) => ({ viewIndex: index >= s.history.length - 1 ? null : Math.max(0, index) })),

    // ------------------------------------------------------------ inputs for the next step
    toggleClick: (node) => {
      if (!get().state || get().ended) return;
      const has = get().pending.some((a) => a.action === 'click' && a.node === node);
      if (!has) log('click', { node });
      set((s) => ({
        pending: has ? s.pending.filter((a) => !(a.action === 'click' && a.node === node)) : [...s.pending, { action: 'click', node }],
      }));
    },
    setRegister: (register, value) => {
      if (!get().state || get().ended) return;
      log('set', { register, value });
      set((s) => ({ pending: [...s.pending.filter((a) => !(a.action === 'set' && a.register === register)), { action: 'set', register, value }] }));
    },
    unqueue: (index) => set((s) => ({ pending: s.pending.filter((_, i) => i !== index) })),
  };
});

// Editing the diagram resets the live run.
useDiagramStore.subscribe((s, prev) => { if (s.revision !== prev.revision) useRunStore.getState().reset(); });

export default useRunStore;
