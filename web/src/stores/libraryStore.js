import { create } from 'zustand';
import { deleteItem, listItems, loadItem, LibraryUnavailable, renameItem, saveItem } from '../lib/library';
import { serialiseProject } from '../lib/model';
import useDiagramStore from './diagramStore';
import useRecordStore from './recordStore';
import useReplayStore from './replayStore';

/** The recording the library would save: the one being replayed, else the last one made here. */
export function currentRecording() {
  return useReplayStore.getState().recording || useRecordStore.getState().recording;
}

/**
 * The local library: projects and recordings in this browser's storage, on this device only. Every
 * call is wrapped, so a browser without usable storage shows a short notice and nothing else breaks.
 */
const useLibraryStore = create((set, get) => {
  const failed = (e) => {
    if (e instanceof LibraryUnavailable) set({ status: 'unavailable', notice: e.message });
    else set({ notice: e.message });
  };

  return {
    open: false,
    status: 'idle', // idle | loading | ready | unavailable
    items: [],
    notice: null,

    setOpen: (open) => { set({ open }); if (open) get().refresh(); },

    refresh: async () => {
      set((s) => ({ status: s.status === 'ready' ? 'ready' : 'loading' }));
      try {
        set({ items: await listItems(), status: 'ready' });
      } catch (e) { failed(e); }
    },

    saveProject: async (title) => {
      const s = useDiagramStore.getState();
      try {
        await saveItem('project', title || s.extras?.title || s.diagramId, serialiseProject(s));
        set({ notice: null });
        await get().refresh();
        return true;
      } catch (e) { failed(e); return false; }
    },

    saveRecording: async (title) => {
      const recording = currentRecording();
      if (!recording) return false;
      try {
        await saveItem('recording', title || recording.title || 'Recording', recording);
        set({ notice: null });
        await get().refresh();
        return true;
      } catch (e) { failed(e); return false; }
    },

    /** Open an item: a project into the editor, a recording into replay mode. */
    openItem: async (item) => {
      let doc;
      try { doc = await loadItem(item.id); } catch (e) { failed(e); return false; }
      if (item.type === 'recording') {
        const ok = useReplayStore.getState().open(doc, `“${item.title}” from the library`);
        if (ok) set({ open: false });
        return ok;
      }
      useReplayStore.getState().close();
      const ok = useDiagramStore.getState().loadProject(doc, `“${item.title}” from the library`);
      if (ok) { useDiagramStore.getState().markSaved(); set({ open: false }); }
      return ok;
    },

    rename: async (item, title) => {
      if (!title.trim() || title === item.title) return;
      try { await renameItem(item.id, title.trim()); await get().refresh(); } catch (e) { failed(e); }
    },

    remove: async (item) => {
      try { await deleteItem(item.id); await get().refresh(); } catch (e) { failed(e); }
    },
  };
});

export default useLibraryStore;
