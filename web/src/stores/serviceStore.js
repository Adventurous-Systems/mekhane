import { create } from 'zustand';
import { api } from '../lib/api';

/** Whether the service answers, and the list of examples it offers. */
const useServiceStore = create((set, get) => ({
  status: 'checking', // checking | up | down
  health: null,
  examples: [],
  examplesError: null,

  check: async () => {
    const was = get().status;
    try {
      const health = await api('/api/health');
      set({ status: 'up', health });
      if (was !== 'up' || !get().examples.length) await get().loadExamples();
      return true;
    } catch {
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
      set({ examplesError: e.message });
    }
  },
}));

export default useServiceStore;
