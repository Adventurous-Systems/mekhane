import { useEffect, useRef, useState } from 'react';
import useLibraryStore, { currentRecording } from '../stores/libraryStore';
import useDiagramStore from '../stores/diagramStore';
import useReplayStore, { replayActive } from '../stores/replayStore';
import useRecordStore from '../stores/recordStore';
import { formatSize } from '../lib/recording';

const when = new Intl.DateTimeFormat('en-GB', { dateStyle: 'medium', timeStyle: 'short' });

const confirmDiscard = () => useReplayStore.getState().status !== 'off' || !useDiagramStore.getState().dirty
  || window.confirm('Discard the unsaved changes to the current diagram? Export or save it to the library first to keep them.');

function Item({ item }) {
  const [renaming, setRenaming] = useState(false);
  const [text, setText] = useState(item.title);
  const { openItem, rename, remove } = useLibraryStore.getState();
  return (
    <li className="library__item" data-testid="library-item" data-type={item.type} data-title={item.title}>
      <div className="library__line">
        <span className={`tag ${item.type === 'recording' ? 'tag--flow' : ''}`}>{item.type}</span>
        {renaming ? (
          <input className="field__input library__rename" value={text} autoFocus data-testid="library-rename-input"
                 onChange={(e) => setText(e.target.value)}
                 onKeyDown={(e) => {
                   if (e.key === 'Enter') { rename(item, text); setRenaming(false); }
                   if (e.key === 'Escape') { setText(item.title); setRenaming(false); }
                 }}
                 onBlur={() => { rename(item, text); setRenaming(false); }} />
        ) : <span className="library__title">{item.title}</span>}
      </div>
      <div className="library__line">
        <span className="muted">{when.format(new Date(item.savedAt))} · {formatSize(item.size)}</span>
        <span className="library__actions">
          <button type="button" className="btn btn--small" data-testid="library-open"
                  onClick={() => { if (item.type === 'recording' || confirmDiscard()) openItem(item); }}>Open</button>
          <button type="button" className="btn btn--small" data-testid="library-rename" onClick={() => { setText(item.title); setRenaming(true); }}>Rename</button>
          <button type="button" className="btn btn--small btn--danger" data-testid="library-delete"
                  onClick={() => { if (window.confirm(`Delete “${item.title}” from the library on this device? This cannot be undone.`)) remove(item); }}>Delete</button>
        </span>
      </div>
    </li>
  );
}

/** The local library: projects and recordings kept in this browser, on this device only. */
export default function LibraryMenu() {
  const open = useLibraryStore((s) => s.open);
  const status = useLibraryStore((s) => s.status);
  const items = useLibraryStore((s) => s.items);
  const notice = useLibraryStore((s) => s.notice);
  const setOpen = useLibraryStore((s) => s.setOpen);
  const replay = useReplayStore(replayActive);
  const replayed = useReplayStore((s) => s.recording);
  const lastMade = useRecordStore((s) => s.recording);
  const projectTitle = useDiagramStore((s) => String(s.extras?.title || s.diagramId));
  const recording = replayed || lastMade;
  const [title, setTitle] = useState('');
  const [what, setWhat] = useState('project');
  const ref = useRef(null);

  useEffect(() => {
    if (!open) return undefined;
    const close = (e) => { if (ref.current && !ref.current.contains(e.target)) setOpen(false); };
    const esc = (e) => { if (e.key === 'Escape') setOpen(false); };
    document.addEventListener('mousedown', close);
    document.addEventListener('keydown', esc);
    return () => { document.removeEventListener('mousedown', close); document.removeEventListener('keydown', esc); };
  }, [open, setOpen]);

  // Suggest a title for whatever would be saved.
  const kind = replay ? 'recording' : what;
  useEffect(() => {
    if (open) setTitle(kind === 'recording' ? (currentRecording()?.title || '') : projectTitle);
  }, [open, kind, projectTitle, recording]);

  const save = async () => {
    const lib = useLibraryStore.getState();
    if (kind === 'recording') await lib.saveRecording(title.trim());
    else await lib.saveProject(title.trim());
  };

  return (
    <div className="menu" ref={ref}>
      <button type="button" className="btn" aria-haspopup="dialog" aria-expanded={open} data-testid="library" onClick={() => setOpen(!open)}>
        Library &#9662;
      </button>
      {open && (
        <div className="menu__list menu__list--wide library" role="dialog" aria-label="Library" data-testid="library-panel">
          <p className="menu__note">Kept in this browser on this device only. Nothing is sent to a server.</p>
          {status === 'unavailable' ? (
            <p className="menu__note field__note--bad" data-testid="library-unavailable">{notice}</p>
          ) : (
            <>
              <div className="library__save">
                {!replay && (
                  <div className="seg seg--small">
                    <button type="button" className={`seg__btn ${what === 'project' ? 'seg__btn--on' : ''}`} onClick={() => setWhat('project')} data-testid="library-kind-project">Project</button>
                    <button type="button" className={`seg__btn ${what === 'recording' ? 'seg__btn--on' : ''}`} onClick={() => setWhat('recording')} disabled={!recording}
                            data-testid="library-kind-recording" title={recording ? 'The last recording made in this tab' : 'Save a recording first'}>Last recording</button>
                  </div>
                )}
                <input className="field__input" value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Title" data-testid="library-title"
                       onKeyDown={(e) => { if (e.key === 'Enter') save(); }} />
                <button type="button" className="btn btn--small btn--primary" onClick={save} disabled={kind === 'recording' && !recording} data-testid="library-save">
                  Save {kind === 'recording' ? 'recording' : 'project'}
                </button>
              </div>
              {notice && <p className="menu__note field__note--bad" data-testid="library-notice">{notice}</p>}
              {status === 'loading' && <p className="menu__note">Reading the library…</p>}
              {status === 'ready' && !items.length && <p className="menu__note">Nothing saved yet.</p>}
              <ul className="library__list">{items.map((item) => <Item key={item.id} item={item} />)}</ul>
            </>
          )}
        </div>
      )}
    </div>
  );
}
