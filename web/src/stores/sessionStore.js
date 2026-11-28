import { create } from 'zustand';
import { api } from '../lib/api';

/** Actions whose repeated entries for the same target and step collapse into the last value. */
const COALESCE = { set: 'register', param: 'param' };
const COALESCE_MS = 4000;

/**
 * Why logging is for: internal sessions now; research once the owner has bolted on the ethics process
 * and the service runs in research mode (docs/ethics/session-logging.md, "Switching on research use").
 */
export const PURPOSES = [
  { key: 'internal', label: 'Internal session', hint: 'Testing models and the tool with the team and its partners. Nothing is published or used as research data.' },
  { key: 'research', label: 'Research session', hint: 'Results may be published, quoted or used as research data.' },
];
export const RESEARCH_OFF = 'needs the ethics process; see docs/ethics/session-logging.md';

/** Session details. `placeholder` is the name the consent wording uses for the field. */
export const WORKSHOP_FIELDS = [
  { key: 'title', label: 'Session title', placeholder: 'workshop_title', required: true },
  { key: 'organiser', label: 'Organiser', placeholder: 'organiser', required: true },
  { key: 'contact', label: 'Contact', placeholder: 'contact', required: true, hint: 'An email address or phone number participants can use.' },
  { key: 'approval', label: 'Approval reference', hint: 'The ethics approval reference. A research recording without one is refused.' },
  { key: 'withdrawal_deadline', label: 'Withdrawal deadline', placeholder: 'withdrawal_deadline', hint: 'Until when participants can ask for deletion, for example 26 December 2026.' },
  { key: 'retention_date', label: 'Deletion date', placeholder: 'retention_date', hint: 'When the recording will be deleted, for example six months on.' },
];

/**
 * The details to ask for under `purpose`: title, organiser and contact always; the others only when
 * the wording for that purpose names them; the approval reference only for research, where it is
 * required.
 */
export function fieldsFor(purpose, wording) {
  const named = new Set(wording?.text?.placeholders || []);
  return WORKSHOP_FIELDS
    .filter((f) => (f.key === 'approval' ? purpose === 'research' : f.required || named.has(f.placeholder)))
    .map((f) => (f.key === 'approval' ? { ...f, required: true } : f));
}

export const purposeLabel = (purpose) => PURPOSES.find((p) => p.key === purpose)?.label || purpose || 'not stated';

/** The latest consent event for `role`, by time, or null. */
export function latestConsent(consent, role) {
  let latest = null;
  for (const e of consent) if (e.role === role && (!latest || e.at >= latest.at)) latest = e;
  return latest;
}

/** True when `role` may be logged: its latest consent event is a grant of every required statement. */
export function mayLog(consent, role, required = ['log', 'replay']) {
  const e = role ? latestConsent(consent, role) : null;
  return !!e && e.event === 'grant' && required.every((k) => e.items.includes(k));
}

/**
 * True when a recording may carry its session log in a share link: every role named in the log or
 * in the consent events has, as its latest event, a grant that includes "share". Roles that agreed
 * only to logging, declined after granting, or withdrew keep the whole log out of the link.
 */
export function shareableSession(session = [], consent = []) {
  const roles = new Set([...session.map((e) => e.role), ...consent.map((e) => e.role)]);
  for (const role of roles) {
    const e = latestConsent(consent, role);
    if (!e || e.event !== 'grant' || !e.items.includes('share')) return false;
  }
  return true;
}

/** The consent wording with the workshop details filled in; a blank optional field shows as such. */
export function fillWording(text, workshop) {
  const values = Object.fromEntries(WORKSHOP_FIELDS.filter((f) => f.placeholder).map((f) => [f.placeholder, workshop?.[f.key]]));
  return String(text).replace(/\{([a-z_]+)\}/g, (m, key) => (key in values ? (values[key]?.trim() || '[not stated]') : m));
}

/**
 * The session log (docs/BUILD_PLAN.md section 9) and its consent records
 * (docs/ethics/session-logging.md, parts 2 and 3).
 *
 * Switching logging on asks first for the workshop details. Before anything is logged under a role,
 * that role is shown the consent wording from the service; an action is logged only while the role's
 * latest consent event is a grant of the required statements. Declining logs nothing and records
 * nothing. Withdrawing records a withdrawal and deletes the role's logged actions at once. The log
 * travels in a recording beside the trace and never changes the trace.
 */
const useSessionStore = create((set, get) => ({
  logging: false,
  role: '',
  entries: [],
  workshop: null, // {purpose, title, organiser, contact, and the other details its wording names}
  consent: [], // grant and withdraw events, in the order they happened
  declined: [], // roles that chose not to be recorded in this tab; never saved anywhere
  wordings: {}, // purpose -> {purpose, version, text_hash, text} from GET /api/consent?purpose=
  wordingError: null,
  workshopOpen: false,
  consentFor: null, // the role being asked, while the consent dialog is open

  /** Switch logging on (asking for the workshop details first) or off. */
  setLogging: (on) => {
    if (!on) { set({ logging: false, workshopOpen: false, consentFor: null }); return; }
    if (!get().workshop) { set({ workshopOpen: true }); return; }
    set({ logging: true });
    get().askIfNeeded();
  },
  cancelWorkshop: () => set({ workshopOpen: false }),
  /** Keep the session details for `purpose`; only the fields its wording asks for are kept. */
  saveWorkshop: (details, purpose = 'internal') => {
    const wording = get().wordings[purpose];
    if (!wording) return 'The consent wording for this purpose has not loaded, so logging cannot start.';
    const fields = fieldsFor(purpose, wording);
    const workshop = { purpose, ...Object.fromEntries(fields.map(({ key }) => [key, String(details[key] ?? '').trim()])) };
    const missing = fields.filter((f) => f.required && !workshop[f.key]).map((f) => f.label.toLowerCase());
    if (missing.length) return `Fill in the ${missing.join(', ')}.`;
    set({ workshop, workshopOpen: false, logging: true });
    get().askIfNeeded();
    return null;
  },

  /** A new role name, committed (Enter or leaving the box). */
  setRole: (role) => {
    const next = String(role).trim().slice(0, 100);
    if (next === get().role) return;
    set({ role: next });
    get().askIfNeeded();
  },

  /** Ask the current role for consent, unless it has answered already in this tab. */
  askIfNeeded: () => {
    const { logging, role, consent, declined } = get();
    if (!logging || !role || declined.includes(role) || latestConsent(consent, role)) return;
    get().askConsent(role);
  },
  askConsent: async (role) => {
    set((s) => ({ consentFor: role, declined: s.declined.filter((r) => r !== role) }));
    await get().loadWording();
  },
  /** The wording for `purpose` (the session's, by default), fetched once from the service. */
  loadWording: async (purpose = get().workshop?.purpose || 'internal') => {
    if (get().wordings[purpose]) return get().wordings[purpose];
    try {
      const wording = await api(`/api/consent?purpose=${encodeURIComponent(purpose)}`);
      set((s) => ({ wordings: { ...s.wordings, [purpose]: wording }, wordingError: null }));
      return wording;
    } catch (e) {
      set({
        wordingError: e.status === 403
          ? `The service does not offer the ${purpose} wording: ${e.message}`
          : `The consent wording comes from the service, which did not answer (${e.message}). Nothing is logged until it can be shown.`,
      });
      return null;
    }
  },

  /** The role agreed: record a grant of the ticked statements under the wording shown. */
  grant: (items, team) => {
    const { consentFor: role, wordings, workshop } = get();
    const wording = wordings[workshop?.purpose || 'internal'];
    if (!role || !wording) return;
    const event = { at: new Date().toISOString(), role, event: 'grant', text_hash: wording.text_hash, items: [...items], team: !!team };
    set((s) => ({ consent: [...s.consent, event], consentFor: null }));
  },
  /** The role declined: nothing is recorded, and its actions are not logged. */
  decline: () => set((s) => ({ declined: s.consentFor ? [...new Set([...s.declined, s.consentFor])] : s.declined, consentFor: null })),
  closeConsent: () => set({ consentFor: null }),

  /** Withdraw a role: record the withdrawal and delete every action logged under it, at once. */
  withdraw: (role) => {
    const latest = latestConsent(get().consent, role);
    if (!latest || latest.event !== 'grant') return;
    const event = { at: new Date().toISOString(), role, event: 'withdraw', text_hash: latest.text_hash, items: [] };
    set((s) => ({ consent: [...s.consent, event], entries: s.entries.filter((e) => e.role !== role) }));
  },

  /** Forget the whole session: log, consent records and workshop details. */
  clear: () => set({ entries: [], consent: [], declined: [], workshop: null, logging: false, consentFor: null, workshopOpen: false }),

  /**
   * Append `{at, role, step, action, ...fields}` if logging is on and the role's latest consent is a
   * grant. Typing a value fires once per keystroke, so a `set` or `param` entry that follows one for
   * the same target and step within a few seconds replaces it, keeping the value settled on.
   */
  log: (action, step, fields = {}) => {
    const { logging, role, entries, consent } = get();
    if (!logging || !mayLog(consent, role)) return;
    const entry = { at: new Date().toISOString(), role, step, action, ...fields };
    const key = COALESCE[action];
    const last = entries[entries.length - 1];
    if (key && last && last.action === action && last[key] === fields[key] && last.step === step && last.role === role
        && Date.parse(entry.at) - Date.parse(last.at) < COALESCE_MS) {
      set({ entries: [...entries.slice(0, -1), entry] });
      return;
    }
    set({ entries: [...entries, entry] });
  },
}));

/** What the run bar says about logging: off, on for a role, or on but not logging that role. */
export function loggingState(s) {
  if (!s.logging) return { kind: 'off' };
  if (!s.role) return { kind: 'norole' };
  if (mayLog(s.consent, s.role)) return { kind: 'on' };
  if (s.consentFor === s.role) return { kind: 'asking' };
  return { kind: 'not' };
}

export default useSessionStore;
