import { create } from 'zustand';
import { api } from '../lib/api';
import { compactInputs, defaultTitle, downloadRecording, firstDifference, fullTrace, parseTrace } from '../lib/recording';
import { LINK_LIMIT, shareLink, withoutSession } from '../lib/share';
import { serialiseProject } from '../lib/model';
import useDiagramStore, { currentDiagram } from './diagramStore';
import useRunStore, { stepsTaken } from './runStore';
import useServiceStore from './serviceStore';
import useSessionStore, { shareableSession } from './sessionStore';

/**
 * The share link for a recording. The session log, consent records and workshop details go into it
 * only if every role agreed to sharing (docs/ethics/session-logging.md, part 3); otherwise it carries
 * the model run alone and says so with `&log=omitted`.
 */
export async function linkFor(recording) {
  const hasLog = !!(recording.session?.length || recording.consent?.length || recording.workshop);
  const logOmitted = hasLog && !shareableSession(recording.session, recording.consent);
  const link = await shareLink(logOmitted ? withoutSession(recording) : recording, { logOmitted });
  return { link, logOmitted };
}

/** The title the record panel suggests: the project's title or diagram id, then the parameters. */
export function suggestedTitle() {
  const d = useDiagramStore.getState();
  const params = Object.fromEntries(d.params.map((p) => [p.name, p.value]));
  return defaultTitle(String(d.extras?.title || d.diagramId || 'Untitled'), params);
}

/**
 * Saving a run as a recording. The service makes the recording (POST /api/record) by re-running the
 * project with the seed, parameters and the inputs sent at each step, so the trace bytes and hash
 * are exactly the engine's. The browser then checks that the trace matches the session it saw.
 */
const useRecordStore = create((set, get) => ({
  open: false,
  title: '',
  status: 'idle', // idle | busy | done | error
  error: null,
  errors: [], // the service's own sentences, for example the consent problems
  recording: null, // the last recording made in this tab
  logOmitted: false, // the share link leaves the session log out
  mismatch: null, // a sentence when the recorded trace does not match the session shown
  link: null,
  linkSize: 0,
  linkStatus: 'idle', // idle | busy | done | error
  linkError: null,
  copied: null, // null | 'yes' | 'no'

  openPanel: () => set({ open: true, title: suggestedTitle(), status: 'idle', error: null, errors: [], copied: null }),
  close: () => set({ open: false }),
  setTitle: (title) => set({ title }),

  save: async () => {
    if (get().status === 'busy') return;
    const run = useRunStore.getState();
    const steps = stepsTaken(run);
    if (!steps) { set({ status: 'error', error: 'Take at least one step before recording.' }); return; }
    const diagram = currentDiagram();
    const { entries: session, workshop, consent } = useSessionStore.getState();
    const body = {
      project: serialiseProject(useDiagramStore.getState()),
      seed: run.header?.seed ?? run.seed,
      params: { ...diagram.params },
      inputs: compactInputs(run.inputsByStep),
      steps,
      title: get().title.trim() || suggestedTitle(),
    };
    if (session.length || consent.length) {
      body.session = session;
      body.workshop = workshop;
      body.consent = consent;
    }
    set({ status: 'busy', error: null, errors: [], mismatch: null, link: null, linkStatus: 'idle', copied: null });
    try {
      const recording = await api('/api/record', body);
      let mismatch = null;
      try {
        const diff = firstDifference(parseTrace(fullTrace(recording)).history, run.history);
        if (!diff.identical) mismatch = `The recorded run differs from the session shown at step ${diff.step} (${diff.why}).`;
      } catch (e) {
        mismatch = `The recording's trace could not be read: ${e.message}`;
      }
      set({ status: 'done', recording, mismatch });
      get().makeLink();
    } catch (e) {
      if (e.unreachable) useServiceStore.getState().suspect();
      const consentErrors = (e.errors || []).filter((x) => x.loc === 'consent');
      if (consentErrors.length) {
        set({ status: 'error', error: 'The service refused the session log: its consent records do not cover it.', errors: consentErrors });
        return;
      }
      if (e.errors?.length) useDiagramStore.getState().setRunErrors(e.errors, diagram);
      set({ status: 'error', error: e.message, errors: (e.errors || []).filter((x) => x.msg !== e.message) });
    }
  },

  /**
   * Build the share link for the last recording (no request: it is all in the fragment). The session
   * log, consent records and workshop details go into the link only if every role agreed to sharing;
   * otherwise the link carries the model run alone. The file keeps everything.
   */
  makeLink: async (recording = get().recording) => {
    if (!recording) return null;
    set({ linkStatus: 'busy', linkError: null, link: null, linkSize: 0, logOmitted: false });
    try {
      const { link, logOmitted } = await linkFor(recording);
      set({ linkStatus: 'done', link, linkSize: link.length, logOmitted });
      return link;
    } catch (e) {
      set({ linkStatus: 'error', linkError: e.message });
      return null;
    }
  },

  copyLink: async () => {
    const { link } = get();
    if (!link) return;
    try {
      await navigator.clipboard.writeText(link);
      set({ copied: 'yes' });
    } catch {
      set({ copied: 'no' });
    }
  },

  download: () => { const r = get().recording; if (r) downloadRecording(r); },
}));

export const linkTooLong = (size) => size > LINK_LIMIT;

export default useRecordStore;
