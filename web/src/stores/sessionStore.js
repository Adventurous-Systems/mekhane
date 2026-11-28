import { create } from 'zustand';

/** Actions whose repeated entries for the same target and step collapse into the last value. */
const COALESCE = { set: 'register', param: 'param' };
const COALESCE_MS = 4000;

/**
 * The session log (docs/BUILD_PLAN.md section 9): while logging is on, every human action is kept
 * with the time, the role typed by the participant and the step it applies to. The log travels in a
 * recording beside the trace and never changes the trace. There is no consent step by the owner's
 * decision; the run bar shows plainly whenever logging is on.
 */
const useSessionStore = create((set, get) => ({
  logging: false,
  role: '',
  entries: [],

  setLogging: (logging) => set({ logging: !!logging }),
  setRole: (role) => set({ role }),
  clear: () => set({ entries: [] }),

  /**
   * Append `{at, role, step, action, ...fields}` while logging is on. Typing a value fires once per
   * keystroke, so a `set` or `param` entry that follows one for the same target and step within a
   * few seconds replaces it, keeping the value the person settled on.
   */
  log: (action, step, fields = {}) => {
    const { logging, role, entries } = get();
    if (!logging) return;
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

export default useSessionStore;
