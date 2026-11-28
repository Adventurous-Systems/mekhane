import { create } from 'zustand';
import { api, apiLocked } from '../lib/api';

/**
 * Whether the service answers, what it can do, and the list of examples it offers. In replay mode
 * the API is locked and nothing here sends a request unless the person asks (`explicit`).
 */
const useServiceStore = create((set, get) => ({
  status: 'checking', // checking | up | down
  health: null,
  examples: [],
  examplesError: null,

  check: async ({ explicit = false } = {}) => {
    if (apiLocked() && !explicit) return get().status === 'up';
    const was = get().status;
    try {
      const health = await api('/api/health', undefined, { allowLocked: explicit });
      set({ status: 'up', health });
      if (!apiLocked() && (was !== 'up' || !get().examples.length)) await get().loadExamples();
      return true;
    } catch (e) {
      if (e.locked) return false;
      set({ status: 'down' });
      return false;
    }
  },

  /** Called when a request fails as if the service had gone away; health decides. */
  suspect: () => { get().check(); },

  loadExamples: async () => {
    try {
      const list = await api('/api/examples');
      set({ examples: Array.isArray(list) ? list : [], examplesError: null });
    } catch (e) {
      if (!e.locked) set({ examplesError: e.message });
    }
  },
}));

/** True when the service said it can convert WebM to MP4 and GIF (ffmpeg is installed). */
export const canConvert = (s) => s.status === 'up' && s.health?.video_conversion === true;

export default useServiceStore;
