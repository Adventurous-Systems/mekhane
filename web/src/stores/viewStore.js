import { create } from 'zustand';

// How the canvas draws a diagram: connections right-angled ('step') or curved, and whether the faint
// dashed lines from each node a register, end condition or assertion reads are shown. Per-viewer
// preferences, kept in the browser when it can be; the diagram and the project file do not depend on them.
const ROUTING_KEY = 'mekhane.canvas.routing';
const READS_KEY = 'mekhane.canvas.reads';
const ROUTINGS = ['step', 'curved'];

function read(key) {
  try { return window.localStorage.getItem(key); } catch { return null; }
}

function write(key, value) {
  try { window.localStorage.setItem(key, value); } catch { /* storage unavailable: keep it for this visit */ }
}

const useViewStore = create((set) => ({
  routing: ROUTINGS.includes(read(ROUTING_KEY)) ? read(ROUTING_KEY) : 'step',
  showReads: read(READS_KEY) !== 'off',
  setRouting: (routing) => {
    if (!ROUTINGS.includes(routing)) return;
    write(ROUTING_KEY, routing);
    set({ routing });
  },
  setShowReads: (showReads) => {
    write(READS_KEY, showReads ? 'on' : 'off');
    set({ showReads: !!showReads });
  },
}));

export default useViewStore;
