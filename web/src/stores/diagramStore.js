import { create } from 'zustand';
import { applyNodeChanges, applyEdgeChanges } from '@xyflow/react';
import * as M from '../lib/model';
import { api, apiLocked, normaliseErrors } from '../lib/api';
import { locateAll } from '../lib/errors';
import useServiceStore from './serviceStore';
import useSessionStore from './sessionStore';

const EMPTY = {
  diagramId: 'untitled', resolution: 'mm', params: [], nodes: [], edges: [], extras: {},
  // Schema 0.2 (semantics section 16): declared resource types, and whether items are followed.
  schemaVersion: '0.1', types: [], itemsMode: 'tracked',
};

const deselect = (x) => (x.selected ? { ...x, selected: false } : x);
const selectOnly = (list, id) => list.map((x) => (x.id === id ? (x.selected ? x : { ...x, selected: true }) : deselect(x)));

/** Trader legs that named a removed pool are emptied, so validation reports them instead of guessing. */
function clearLegs(nodes, removed) {
  if (!removed.length) return nodes;
  const gone = new Set(removed);
  return nodes.map((n) => {
    if (n.type !== 'trader' || !n.data.legs.some((l) => gone.has(l.from) || gone.has(l.to))) return n;
    const legs = n.data.legs.map((l) => ({ ...l, from: gone.has(l.from) ? '' : l.from, to: gone.has(l.to) ? '' : l.to }));
    return { ...n, data: { ...n.data, legs } };
  });
}

function targetsOf(...lists) {
  const t = {};
  for (const list of lists) for (const e of list) if (e.target) t[`${e.target.kind}:${e.target.id}`] = true;
  return t;
}

/**
 * The diagram being edited. `revision` increases on every change to the diagram itself (not to the
 * layout or the selection); the run store listens to it and resets the live run.
 */
const useDiagramStore = create((set, get) => {
  const commit = (patch) => set((s) => ({ ...(typeof patch === 'function' ? patch(s) : patch), revision: s.revision + 1, dirty: true }));

  return {
    ...EMPTY,
    revision: 0,
    layoutVersion: 0,
    dirty: false,
    connectKind: 'resource',
    selection: null, // {kind: 'node'|'edge', id}
    notice: null, // {level: 'info'|'error', title, lines}
    validation: { status: 'idle', errors: [], hash: null },
    runErrors: [],
    errorTargets: {},

    // ------------------------------------------------------------ xyflow callbacks
    onNodesChange: (changes) => {
      const removed = changes.filter((c) => c.type === 'remove').map((c) => c.id);
      const nodes = applyNodeChanges(changes, get().nodes);
      // Moving a node changes the layout, which the project file keeps, but not the diagram.
      const moved = changes.some((c) => c.type === 'position');
      if (!removed.length) { set(moved ? { nodes, dirty: true } : { nodes }); return; }
      const sel = get().selection;
      commit({ nodes: clearLegs(nodes, removed), selection: sel && removed.includes(sel.id) ? null : sel });
    },
    onEdgesChange: (changes) => {
      const removed = changes.filter((c) => c.type === 'remove').map((c) => c.id);
      const edges = applyEdgeChanges(changes, get().edges);
      if (!removed.length) { set({ edges }); return; }
      const sel = get().selection;
      commit({ edges, selection: sel && sel.kind === 'edge' && removed.includes(sel.id) ? null : sel });
    },
    onConnect: ({ source, target }) => {
      const s = get();
      const kind = s.connectKind;
      const id = M.nextId(M.CONNECTION_PREFIX[kind], M.takenIds(s));
      const fromKind = s.nodes.find((n) => n.id === source)?.type;
      const edge = { id, source, target, type: 'mk', selected: true, data: M.defaultConnectionData(kind, fromKind) };
      commit({ edges: [...s.edges.map(deselect), edge], nodes: s.nodes.map(deselect), selection: { kind: 'edge', id } });
    },
    setSelectionFromFlow: ({ nodes, edges }) => {
      const next = nodes.length ? { kind: 'node', id: nodes[0].id } : edges.length ? { kind: 'edge', id: edges[0].id } : null;
      const cur = get().selection;
      if (cur?.kind === next?.kind && cur?.id === next?.id) return;
      set({ selection: next });
    },

    // ------------------------------------------------------------ editing
    setConnectKind: (connectKind) => set({ connectKind }),

    select: (kind, id) => {
      const s = get();
      if (!kind) { set({ selection: null, nodes: s.nodes.map(deselect), edges: s.edges.map(deselect) }); return; }
      set({
        selection: { kind, id },
        nodes: kind === 'node' ? selectOnly(s.nodes, id) : s.nodes.map(deselect),
        edges: kind === 'edge' ? selectOnly(s.edges, id) : s.edges.map(deselect),
      });
    },

    addNode: (kind, position) => {
      const s = get();
      const id = M.nextId(kind, M.takenIds(s));
      const pools = s.nodes.filter((n) => n.type === 'pool').map((n) => n.id).sort();
      const node = { id, type: kind, position, selected: true, data: M.defaultNodeData(kind, pools) };
      commit({ nodes: [...s.nodes.map(deselect), node], edges: s.edges.map(deselect), selection: { kind: 'node', id } });
      return id;
    },

    updateNodeData: (id, patch) => commit((s) => ({
      nodes: s.nodes.map((n) => (n.id === id ? { ...n, data: { ...n.data, ...patch } } : n)),
    })),
    updateEdgeData: (id, patch) => commit((s) => ({
      edges: s.edges.map((e) => (e.id === id ? { ...e, data: { ...e.data, ...patch } } : e)),
    })),

    /** Rename a node; connection endpoints and trader legs follow. Expressions are left alone. */
    renameNode: (oldId, newId) => {
      if (oldId === newId) return null;
      const s = get();
      const problem = M.idProblem(newId, M.takenIds(s, oldId));
      if (problem) return problem;
      const swap = (v) => (v === oldId ? newId : v);
      const nodes = s.nodes.map((n) => {
        let m = n.id === oldId ? { ...n, id: newId } : n;
        if (m.type === 'trader' && m.data.legs.some((l) => l.from === oldId || l.to === oldId)) {
          m = { ...m, data: { ...m.data, legs: m.data.legs.map((l) => ({ ...l, from: swap(l.from), to: swap(l.to) })) } };
        }
        return m;
      });
      const edges = s.edges.map((e) => (e.source === oldId || e.target === oldId ? { ...e, source: swap(e.source), target: swap(e.target) } : e));
      const selection = s.selection?.kind === 'node' && s.selection.id === oldId ? { kind: 'node', id: newId } : s.selection;
      commit({ nodes, edges, selection });
      return null;
    },
    renameEdge: (oldId, newId) => {
      if (oldId === newId) return null;
      const s = get();
      const problem = M.idProblem(newId, M.takenIds(s, oldId));
      if (problem) return problem;
      const selection = s.selection?.kind === 'edge' && s.selection.id === oldId ? { kind: 'edge', id: newId } : s.selection;
      commit({ edges: s.edges.map((e) => (e.id === oldId ? { ...e, id: newId } : e)), selection });
      return null;
    },

    deleteNode: (id) => commit((s) => ({
      nodes: clearLegs(s.nodes.filter((n) => n.id !== id), [id]),
      edges: s.edges.filter((e) => e.source !== id && e.target !== id),
      selection: null,
    })),
    deleteEdge: (id) => commit((s) => ({ edges: s.edges.filter((e) => e.id !== id), selection: null })),

    setDiagramId: (id) => {
      if (!M.ID_RE.test(id)) return 'Use a lower-case letter, then lower-case letters, digits or _.';
      if (id !== get().diagramId) commit({ diagramId: id });
      return null;
    },
    setResolution: (resolution) => commit({ resolution }),
    setTypes: (types) => commit({ types }),
    setItemsMode: (itemsMode) => commit({ itemsMode }),
    addParam: () => commit((s) => ({ params: [...s.params, { name: M.nextId('param', M.takenIds(s)), value: 0 }] })),
    renameParam: (index, name) => {
      const s = get();
      const old = s.params[index]?.name;
      if (old === name) return null;
      const problem = M.idProblem(name, M.takenIds(s, old));
      if (problem) return problem;
      commit({ params: s.params.map((p, i) => (i === index ? { ...p, name } : p)) });
      return null;
    },
    setParamValue: (index, value) => {
      const name = get().params[index]?.name;
      if (name === undefined || get().params[index].value === value) return;
      // A parameter change resets the run, so it applies to step 0 of the next one.
      useSessionStore.getState().log('param', 0, { param: name, value });
      commit((s) => ({ params: s.params.map((p, i) => (i === index ? { ...p, value } : p)) }));
    },
    removeParam: (index) => commit((s) => ({ params: s.params.filter((_, i) => i !== index) })),
    /**
     * Turn a parameter into a sweep, or back. `sweep` is `{on, text}` with the values as typed. It is
     * a run setting, not part of the diagram, so it does not reset the run or change the revision.
     */
    setParamSweep: (index, patch) => set((s) => ({
      params: s.params.map((p, i) => (i === index ? { ...p, sweep: { on: false, text: '', ...(p.sweep || {}), ...patch } } : p)),
    })),

    // ------------------------------------------------------------ files
    loadProject: (input, label) => {
      let imported;
      try {
        imported = M.importProject(input);
      } catch (e) {
        set({ notice: { level: 'error', title: `Could not open ${label}`, lines: [e.message] } });
        return false;
      }
      const { notes, ...diagram } = imported;
      set((s) => ({
        ...diagram,
        revision: s.revision + 1,
        layoutVersion: s.layoutVersion + 1,
        dirty: false,
        selection: null,
        runErrors: [],
        validation: { status: 'idle', errors: [], hash: null },
        errorTargets: {},
        notice: notes.length ? { level: 'info', title: `Opened ${label}, with notes`, lines: notes } : null,
      }));
      return true;
    },
    newDiagram: () => set((s) => ({
      ...EMPTY,
      revision: s.revision + 1,
      layoutVersion: s.layoutVersion + 1,
      dirty: false,
      selection: null,
      runErrors: [],
      validation: { status: 'idle', errors: [], hash: null },
      errorTargets: {},
      notice: null,
    })),
    markSaved: () => set({ dirty: false }),
    markDirty: () => set({ dirty: true }),
    setNotice: (notice) => set({ notice }),

    // ------------------------------------------------------------ errors
    setValidation: (validation) => set((s) => ({ validation, errorTargets: targetsOf(validation.errors, s.runErrors) })),
    setRunErrors: (errors, diagram) => {
      const runErrors = locateAll(errors, diagram);
      set((s) => ({ runErrors, errorTargets: targetsOf(s.validation.errors, runErrors) }));
    },
    clearRunErrors: () => set((s) => (s.runErrors.length ? { runErrors: [], errorTargets: targetsOf(s.validation.errors) } : {})),
  };
});

export const currentDiagram = () => M.serialiseDiagram(useDiagramStore.getState());

// ---------------------------------------------------------------- validation on edit

let timer = null;
let seq = 0;

async function validateNow() {
  const my = (seq += 1);
  const st = useDiagramStore.getState();
  if (apiLocked()) return; // replay mode sends nothing
  if (useServiceStore.getState().status !== 'up') {
    st.setValidation({ status: 'unavailable', errors: [], hash: null });
    return;
  }
  const diagram = M.serialiseDiagram(st);
  useDiagramStore.setState((s) => ({ validation: { ...s.validation, status: 'pending' } }));
  try {
    const res = await api('/api/validate', { diagram });
    if (my !== seq) return;
    const errors = locateAll(normaliseErrors({ errors: res.errors || [] }), diagram);
    useDiagramStore.getState().setValidation({ status: res.ok ? 'ok' : 'invalid', errors, hash: res.diagram_hash ?? null });
  } catch (e) {
    if (my !== seq) return;
    if (e.unreachable) useServiceStore.getState().suspect();
    const errors = e.unreachable ? [] : locateAll(e.errors || [], diagram);
    useDiagramStore.getState().setValidation({
      status: errors.length ? 'invalid' : 'unavailable', errors, hash: null, message: e.message,
    });
  }
}

function scheduleValidation() {
  clearTimeout(timer);
  timer = setTimeout(validateNow, 350);
}

/** Check the diagram again soon, for example on leaving replay mode, where checking was skipped. */
export const revalidate = () => scheduleValidation();

useDiagramStore.subscribe((s, prev) => { if (s.revision !== prev.revision) scheduleValidation(); });
useServiceStore.subscribe((s, prev) => { if (s.status !== prev.status) scheduleValidation(); });

export default useDiagramStore;
