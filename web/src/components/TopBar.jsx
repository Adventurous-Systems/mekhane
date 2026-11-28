import { useEffect, useRef, useState } from 'react';
import useDiagramStore from '../stores/diagramStore';
import useServiceStore from '../stores/serviceStore';
import { api } from '../lib/api';
import { serialiseProject } from '../lib/model';

const confirmDiscard = () => !useDiagramStore.getState().dirty
  || window.confirm('Discard the unsaved changes to the current diagram? Export first to keep them.');

function ExamplesMenu() {
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(null);
  const status = useServiceStore((s) => s.status);
  const examples = useServiceStore((s) => s.examples);
  const examplesError = useServiceStore((s) => s.examplesError);
  const loadExamples = useServiceStore((s) => s.loadExamples);
  const loadProject = useDiagramStore((s) => s.loadProject);
  const setNotice = useDiagramStore((s) => s.setNotice);
  const ref = useRef(null);

  useEffect(() => {
    if (!open) return undefined;
    const close = (e) => { if (ref.current && !ref.current.contains(e.target)) setOpen(false); };
    const esc = (e) => { if (e.key === 'Escape') setOpen(false); };
    document.addEventListener('mousedown', close);
    document.addEventListener('keydown', esc);
    return () => { document.removeEventListener('mousedown', close); document.removeEventListener('keydown', esc); };
  }, [open]);

  const choose = async (ex) => {
    if (!confirmDiscard()) return;
    setLoading(ex.id);
    try {
      const project = await api(`/api/examples/${encodeURIComponent(ex.id)}`);
      if (loadProject(project, ex.title || ex.id)) setOpen(false);
    } catch (e) {
      setNotice({ level: 'error', title: `Could not open the example ${ex.id}`, lines: [e.message] });
      if (e.unreachable) useServiceStore.getState().suspect();
    } finally {
      setLoading(null);
    }
  };

  return (
    <div className="menu" ref={ref}>
      <button type="button" className="btn" aria-haspopup="menu" aria-expanded={open} data-testid="examples"
              onClick={() => { setOpen((o) => !o); if (!open && status === 'up' && !examples.length) loadExamples(); }}>
        Examples &#9662;
      </button>
      {open && (
        <div className="menu__list" role="menu">
          {status !== 'up' && <p className="menu__note">Examples come from the service, which is not reachable.</p>}
          {status === 'up' && examplesError && <p className="menu__note">Could not list examples: {examplesError}</p>}
          {status === 'up' && !examplesError && !examples.length && <p className="menu__note">The service lists no examples.</p>}
          {examples.map((ex) => (
            <button key={ex.id} type="button" role="menuitem" className="menu__item" onClick={() => choose(ex)}
                    disabled={loading !== null} data-testid={`example-${ex.id}`}>
              <span className="menu__title">{ex.title || ex.id}{loading === ex.id ? ' …' : ''}</span>
              {ex.description && <span className="menu__desc">{ex.description}</span>}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

function FileButtons() {
  const fileRef = useRef(null);
  const loadProject = useDiagramStore((s) => s.loadProject);
  const newDiagram = useDiagramStore((s) => s.newDiagram);
  const markSaved = useDiagramStore((s) => s.markSaved);
  const setNotice = useDiagramStore((s) => s.setNotice);

  const onFile = async (e) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    let json;
    try {
      json = JSON.parse(await file.text());
    } catch (err) {
      setNotice({ level: 'error', title: `Could not open ${file.name}`, lines: [`The file is not valid JSON: ${err.message}`] });
      return;
    }
    loadProject(json, file.name);
  };

  const exportProject = () => {
    const s = useDiagramStore.getState();
    const text = `${JSON.stringify(serialiseProject(s), null, 2)}\n`;
    const url = URL.createObjectURL(new Blob([text], { type: 'application/json' }));
    const a = document.createElement('a');
    a.href = url;
    a.download = `${s.diagramId || 'diagram'}.json`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    markSaved();
  };

  return (
    <>
      <button type="button" className="btn" onClick={() => { if (confirmDiscard()) newDiagram(); }} data-testid="new">New</button>
      <button type="button" className="btn" onClick={() => { if (confirmDiscard()) fileRef.current?.click(); }} data-testid="import"
              title="Open a project file, or a bare diagram (laid out automatically)">Import</button>
      <input ref={fileRef} type="file" accept=".json,application/json" hidden onChange={onFile} data-testid="import-file" />
      <button type="button" className="btn" onClick={exportProject} data-testid="export" title="Save the diagram and layout as a project file">Export</button>
    </>
  );
}

function ValidationPill() {
  const validation = useDiagramStore((s) => s.validation);
  const nodes = useDiagramStore((s) => s.nodes.length);
  const n = validation.errors.length;
  const map = {
    idle: ['muted', 'not checked'],
    pending: ['muted', 'checking…'],
    ok: ['ok', 'valid'],
    invalid: ['bad', `${n} error${n === 1 ? '' : 's'}`],
    unavailable: ['muted', 'not checked'],
  };
  const [tone, text] = map[validation.status] || map.idle;
  if (!nodes && validation.status !== 'invalid') return null;
  return <span className={`pill pill--${tone}`} data-testid="validation">{text}</span>;
}

export default function TopBar() {
  const diagramId = useDiagramStore((s) => s.diagramId);
  const dirty = useDiagramStore((s) => s.dirty);
  const status = useServiceStore((s) => s.status);
  const health = useServiceStore((s) => s.health);
  return (
    <header className="topbar">
      <span className="topbar__brand">mekhane</span>
      <span className="topbar__diagram mono" title="Diagram id">{diagramId}{dirty ? ' *' : ''}</span>
      <ValidationPill />
      <nav className="topbar__files" aria-label="Files">
        <FileButtons />
        <ExamplesMenu />
      </nav>
      <span className="topbar__spacer" />
      <span className={`pill pill--${status === 'up' ? 'ok' : status === 'down' ? 'bad' : 'muted'}`} data-testid="service-status"
            title={health ? `engine ${health.engine_version}, schema ${health.schema_version}` : undefined}>
        {status === 'up' ? `service ${health?.engine_version ?? ''}`.trim() : status === 'down' ? 'service unreachable' : 'checking service…'}
      </span>
    </header>
  );
}
