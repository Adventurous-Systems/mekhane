import { create } from 'zustand';
import { api, apiBlob, lockApi } from '../lib/api';
import { checkTraceHash, fileStem, firstDifference, isRecording, readRecording, saveBlob } from '../lib/recording';
import { clearFragment, decodePayload, fragmentLogOmitted, fragmentPayload } from '../lib/share';
import { Cancelled, recordWebm } from '../lib/video';
import useDiagramStore, { revalidate } from './diagramStore';
import useRecordStore from './recordStore';
import useRunStore from './runStore';
import useServiceStore from './serviceStore';
import useSweepStore from './sweepStore';

const LOCK = 'Replay mode sends nothing to the service. Press Verify to check the recording, or Edit a copy to run it again.';
const MAX_CONVERT_BYTES = 50e6;

const IDLE = { status: 'idle' };
const CLOSED = {
  recording: null, parsed: null, title: '', label: '', session: [], logOmitted: false,
  hash: { status: 'pending', computed: null },
  playing: false, verification: IDLE, compare: null, video: IDLE,
};

// A page opened on a share link must not contact the service at all, not even for its health, so
// the lock goes on before any component mounts.
const opening = fragmentPayload() !== null;
if (opening) lockApi(LOCK);

const notify = (title, lines) => useDiagramStore.getState().setNotice({ level: 'error', title, lines });

/**
 * Replay mode: a recording's project shown read-only, with the states and events of its trace.
 * Nothing here talks to the service except Verify, Check service and video conversion, each on an
 * explicit press. The trace is loaded into the run store, so the canvas, chart and event list show
 * it exactly as they show a live run.
 */
const useReplayStore = create((set, get) => {
  let timer = null;
  let cancelVideo = false;
  let opened = null; // the link payload last decoded
  const stopTimer = () => { clearTimeout(timer); timer = null; };
  const run = () => useRunStore.getState();

  /** Back to the editor, with the API unlocked; the caller decides what the editor shows. */
  const leave = () => {
    stopTimer();
    cancelVideo = true;
    lockApi(null);
    clearFragment();
    opened = null;
    set({ status: 'off', ...CLOSED });
    run().reset();
    useServiceStore.getState().check();
    revalidate();
  };

  return {
    status: opening ? 'opening' : 'off', // off | opening | on
    ...CLOSED,
    speed: 2, // steps per second, for play and for video

    /** Enter replay mode with a recording object. Returns false, with a notice, if it cannot be read. */
    open: (obj, label, { logOmitted = false } = {}) => {
      let parsed;
      try {
        parsed = readRecording(obj);
      } catch (e) {
        notify(`Could not open ${label}`, [e.message]);
        if (get().status === 'opening') leave();
        return false;
      }
      stopTimer();
      cancelVideo = true;
      lockApi(LOCK);
      useSweepStore.getState().clear();
      useRecordStore.getState().close();
      // Loading the project changes the diagram revision, which resets the run; the trace goes in after.
      if (!useDiagramStore.getState().loadProject(obj.project, parsed.title)) {
        if (get().status !== 'on') leave();
        return false;
      }
      run().loadReplay({
        header: parsed.header, history: parsed.history, eventsByStep: parsed.eventsByStep,
        inputsByStep: obj.run?.inputs || {}, traceHash: obj.trace_hash,
      });
      set({
        ...CLOSED, status: 'on', recording: obj, parsed, title: parsed.title, label,
        session: Array.isArray(obj.session) ? obj.session : [],
        logOmitted: logOmitted && !(Array.isArray(obj.session) && obj.session.length),
      });
      checkTraceHash(obj)
        .then((hash) => { if (get().recording === obj) set({ hash }); })
        .catch(() => { if (get().recording === obj) set({ hash: { status: 'unavailable', computed: null } }); });
      return true;
    },

    /** Open the recording in the URL fragment (#rec=...), if there is one. */
    openFromFragment: async () => {
      const payload = fragmentPayload();
      if (payload === null) return false;
      // React's development mode mounts twice; decode each link once.
      if (opened === payload) return get().status === 'on';
      opened = payload;
      set({ status: get().status === 'on' ? 'on' : 'opening' });
      lockApi(LOCK);
      try {
        const obj = await decodePayload(payload);
        if (!isRecording(obj)) throw new Error('The link does not hold a mekhane recording.');
        if (get().open(obj, 'the shared link', { logOmitted: fragmentLogOmitted() })) return true;
      } catch (e) {
        notify('Could not open the shared recording', [e.message]);
      }
      if (get().status !== 'on') leave();
      else clearFragment();
      return false;
    },

    /** Leave replay mode with the recorded project in the editor, as an unsaved copy. */
    editCopy: () => {
      leave();
      useDiagramStore.getState().markDirty();
    },

    /** Leave replay mode for another file or a library item that the caller loads next. */
    close: () => { if (get().status !== 'off') leave(); },

    // ------------------------------------------------------------ play, step, scrub
    setSpeed: (speed) => set({ speed }),
    play: () => {
      if (get().playing || get().video.status === 'recording') return;
      const r = run();
      if (r.history.length < 2) return;
      if (r.display?.latest) r.setView(0);
      set({ playing: true });
      const tick = () => {
        if (!get().playing) return;
        const now = run();
        if (!now.display || now.display.latest) { set({ playing: false }); return; }
        now.setView(now.display.index + 1);
        if (run().display.latest) { set({ playing: false }); return; }
        timer = setTimeout(tick, 1000 / get().speed);
      };
      timer = setTimeout(tick, 1000 / get().speed);
    },
    pause: () => { stopTimer(); set({ playing: false }); },
    stepBy: (delta) => {
      get().pause();
      const r = run();
      if (!r.display) return;
      r.setView(Math.max(0, Math.min(r.history.length - 1, r.display.index + delta)));
    },
    first: () => { get().pause(); run().setView(0); },
    last: () => { get().pause(); run().setView(run().history.length - 1); },

    // ------------------------------------------------------------ verify (explicit request)
    verify: async () => {
      const recording = get().recording;
      if (!recording || get().verification.status === 'busy') return;
      set({ verification: { status: 'busy' } });
      try {
        const result = await api('/api/verify', { recording }, { allowLocked: true });
        if (get().recording === recording) set({ verification: { status: 'done', result } });
      } catch (e) {
        if (e.unreachable) useServiceStore.setState({ status: 'down' });
        if (get().recording === recording) set({ verification: { status: 'error', message: e.message } });
      }
    },

    // ------------------------------------------------------------ compare
    compareWith: (obj, label) => {
      let parsed;
      try {
        parsed = readRecording(obj);
      } catch (e) {
        set({ compare: { error: e.message, label } });
        return;
      }
      const mine = get();
      set({
        compare: {
          label, title: parsed.title, history: parsed.history, traceHash: obj.trace_hash,
          diff: firstDifference(mine.parsed.history, parsed.history),
          sameHash: obj.trace_hash === mine.recording.trace_hash,
          sameDiagram: parsed.header.diagram_hash === mine.parsed.header.diagram_hash,
        },
      });
    },
    clearCompare: () => set({ compare: null }),

    // ------------------------------------------------------------ video
    exportVideo: async (format) => {
      const busy = ['recording', 'converting'].includes(get().video.status);
      const r = run();
      if (busy || !r.history.length || !get().recording) return;
      get().pause();
      cancelVideo = false;
      const recording = get().recording;
      const history = r.history;
      const back = r.display?.index ?? 0;
      const lastStep = history[history.length - 1].step;
      const stem = fileStem(get().title);
      set({ video: { status: 'recording', format, done: 0, count: history.length } });
      try {
        const webm = await recordWebm({
          count: history.length,
          show: async (i) => run().setView(i),
          elements: () => ({
            diagram: document.querySelector('[data-testid="canvas"] .react-flow'),
            chart: document.querySelector('[data-testid="chart-area"]'),
          }),
          describe: (i) => (history[i].step < 0 ? 'Start' : `Step ${history[i].step} of ${lastStep}`),
          title: get().title,
          foot: `mekhane replay  ·  seed ${get().parsed.header.seed}  ·  trace ${String(recording.trace_hash).slice(0, 16)}…`,
          stepsPerSecond: get().speed,
          onProgress: (done) => set((s) => ({ video: { ...s.video, done } })),
          cancelled: () => cancelVideo || get().recording !== recording,
        });
        if (format === 'webm') {
          saveBlob(webm, `${stem}.webm`);
          set({ video: { status: 'done', format, size: webm.size, name: `${stem}.webm` } });
          return;
        }
        if (webm.size > MAX_CONVERT_BYTES) throw new Error('The WebM is over 50 MB, the most the service converts. Save it as WebM instead.');
        set({ video: { status: 'converting', format, size: webm.size } });
        const out = await apiBlob(`/api/convert?to=${format}`, webm, 'video/webm', { allowLocked: true });
        saveBlob(out, `${stem}.${format}`);
        set({ video: { status: 'done', format, size: out.size, name: `${stem}.${format}` } });
      } catch (e) {
        if (e instanceof Cancelled) { set({ video: IDLE }); return; }
        if (e.unreachable) useServiceStore.setState({ status: 'down' });
        set({ video: { status: 'error', format, message: e.message } });
      } finally {
        if (get().recording === recording) run().setView(back);
      }
    },
    cancelVideo: () => { cancelVideo = true; },
  };
});

export const replayActive = (s) => s.status !== 'off';

export default useReplayStore;
