import { useEffect, useRef, useState } from 'react';
import useRecordStore, { linkTooLong } from '../stores/recordStore';
import useRunStore, { stepsTaken } from '../stores/runStore';
import useSessionStore from '../stores/sessionStore';
import useReplayStore from '../stores/replayStore';
import useLibraryStore from '../stores/libraryStore';
import { compactInputs, fileStem, formatSize } from '../lib/recording';
import { LINK_LIMIT } from '../lib/share';

function Summary() {
  const steps = useRunStore(stepsTaken);
  const seed = useRunStore((s) => s.header?.seed ?? s.seed);
  const inputs = useRunStore((s) => Object.values(compactInputs(s.inputsByStep)).reduce((n, l) => n + l.length, 0));
  const entries = useSessionStore((s) => s.entries);
  const consent = useSessionStore((s) => s.consent);
  const roles = [...new Set(entries.map((e) => e.role))];
  return (
    <p className="field__note" data-testid="record-summary">
      {steps} step{steps === 1 ? '' : 's'} from seed {seed}, with {inputs ? `${inputs} input${inputs === 1 ? '' : 's'}` : 'no inputs'}.{' '}
      {entries.length || consent.length
        ? `The session log goes with it: ${entries.length} action${entries.length === 1 ? '' : 's'}${roles.length ? ` by ${roles.join(', ')}` : ''}, with the workshop details and ${consent.length} consent record${consent.length === 1 ? '' : 's'}.`
        : 'No session log.'}
    </p>
  );
}

function Result() {
  const r = useRecordStore();
  const [libraryNote, setLibraryNote] = useState(null);
  if (r.status !== 'done' || !r.recording) return null;
  const stem = fileStem(r.recording.title);
  return (
    <div className="record__result" data-testid="record-result">
      <p className="field__note">
        Recorded <q>{r.recording.title}</q>. Trace hash <code title={r.recording.trace_hash}>{String(r.recording.trace_hash).slice(0, 16)}…</code>
      </p>
      {r.mismatch && <p className="field__note field__note--bad" role="alert" data-testid="record-mismatch">{r.mismatch}</p>}
      <div className="btn-row">
        <button type="button" className="btn btn--small" onClick={r.download} data-testid="download-recording" title={`${stem}.mekhane-rec.json`}>Download file</button>
        <button type="button" className="btn btn--small" onClick={r.copyLink} disabled={r.linkStatus !== 'done'} data-testid="copy-share-link">Copy share link</button>
        <button type="button" className="btn btn--small" onClick={() => useReplayStore.getState().open(r.recording, 'this tab')} data-testid="open-replay">Open replay</button>
        <button type="button" className="btn btn--small" data-testid="record-to-library"
                onClick={async () => setLibraryNote((await useLibraryStore.getState().saveRecording(r.recording.title)) ? 'Saved in the library on this device.' : useLibraryStore.getState().notice)}>
          Save to library
        </button>
      </div>
      {libraryNote && <p className="field__hint" data-testid="record-library-note">{libraryNote}</p>}
      {r.linkStatus === 'busy' && <p className="field__hint">Making the link…</p>}
      {r.linkStatus === 'error' && <p className="field__note field__note--bad">{r.linkError}</p>}
      {r.linkStatus === 'done' && (
        <div className="field">
          <input className="field__input field__input--mono" readOnly value={r.link} onFocus={(e) => e.target.select()} data-testid="share-link" aria-label="Share link" />
          <span className={`field__hint ${linkTooLong(r.linkSize) ? 'field__hint--warn' : ''}`} data-testid="share-link-size" data-bytes={r.linkSize}>
            Link {formatSize(r.linkSize)}.{' '}
            {linkTooLong(r.linkSize)
              ? `Over about ${formatSize(LINK_LIMIT)}, links break in many browsers, mail and chat tools: share the file instead.`
              : 'The recording travels inside the link, after #; no server stores it. A link cannot be recalled once sent.'}
          </span>
          {r.logOmitted && (
            <p className="field__note field__note--warn" role="status" data-testid="share-log-omitted">
              The session log was left out of this link because not every role agreed to sharing. The link carries the model
              run alone. The downloaded file keeps everything.
            </p>
          )}
          {r.copied === 'yes' && <span className="field__hint" data-testid="copy-status">Copied to the clipboard.</span>}
          {r.copied === 'no' && <span className="field__hint" data-testid="copy-status">The browser did not allow copying: select the link above and copy it.</span>}
        </div>
      )}
    </div>
  );
}

/** Save recording: the service re-runs the session to make a recording; then file, link or replay. */
export default function RecordPanel() {
  const open = useRecordStore((s) => s.open);
  const title = useRecordStore((s) => s.title);
  const status = useRecordStore((s) => s.status);
  const error = useRecordStore((s) => s.error);
  const errors = useRecordStore((s) => s.errors);
  const actions = useRecordStore.getState();
  const ref = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    const esc = (e) => { if (e.key === 'Escape') actions.close(); };
    document.addEventListener('keydown', esc);
    return () => document.removeEventListener('keydown', esc);
  }, [open, actions]);
  if (!open) return null;
  return (
    <div className="popover record" ref={ref} role="dialog" aria-label="Save recording" data-testid="record-panel">
      <div className="popover__head">
        <h2 className="panel-title">Save recording</h2>
        <button type="button" className="btn btn--icon" onClick={actions.close} aria-label="Close" data-testid="record-close">&times;</button>
      </div>
      <label className="field">
        <span className="field__label">Title</span>
        <input className="field__input" value={title} onChange={(e) => actions.setTitle(e.target.value)} data-testid="recording-title" />
      </label>
      <Summary />
      <div className="btn-row">
        <button type="button" className="btn btn--primary" onClick={actions.save} disabled={status === 'busy'} data-testid="record-save">
          {status === 'busy' ? 'Recording…' : status === 'done' ? 'Record again' : 'Record'}
        </button>
      </div>
      {status === 'error' && (
        <div className="field__note field__note--bad" role="alert" data-testid="record-error">
          {error}
          {errors?.length > 0 && <ul className="field__list">{errors.map((e) => <li key={`${e.loc}|${e.msg}`}>{e.msg}</li>)}</ul>}
        </div>
      )}
      <Result />
    </div>
  );
}
