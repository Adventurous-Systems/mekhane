import { useState } from 'react';
import useReplayStore from '../../stores/replayStore';
import useServiceStore, { canConvert } from '../../stores/serviceStore';
import { linkFor, linkTooLong } from '../../stores/recordStore';
import { latestConsent, purposeLabel, WORKSHOP_FIELDS } from '../../stores/sessionStore';
import { downloadRecording, formatSize } from '../../lib/recording';

const short = (h) => (h ? `${String(h).slice(0, 12)}…` : '–');

function Row({ label, children, testid }) {
  return <tr><td className="muted">{label}</td><td data-testid={testid}>{children}</td></tr>;
}

function Details() {
  const recording = useReplayStore((s) => s.recording);
  const parsed = useReplayStore((s) => s.parsed);
  const label = useReplayStore((s) => s.label);
  const inputs = Object.values(recording.run?.inputs || {}).reduce((n, l) => n + (Array.isArray(l) ? l.length : 0), 0);
  const params = Object.entries(parsed.header.params || {}).map(([k, v]) => `${k} = ${v}`).join(', ');
  const steps = parsed.history.filter((h) => h.step >= 0).length;
  return (
    <table className="kv kv--readonly kv--details">
      <tbody>
        <Row label="Opened from">{label}</Row>
        <Row label="Seed" testid="replay-seed">{parsed.header.seed}</Row>
        <Row label="Parameters">{params || 'none'}</Row>
        <Row label="Steps run" testid="replay-steps">{steps}{parsed.ended ? ', ended by an end condition' : ''}</Row>
        <Row label="Inputs">{inputs ? `${inputs} across ${Object.keys(recording.run.inputs).length} step(s)` : 'none'}</Row>
        <Row label="Engine">{parsed.header.engine_version}, {parsed.header.backend}</Row>
        <Row label="Diagram hash"><code title={parsed.header.diagram_hash}>{short(parsed.header.diagram_hash)}</code></Row>
        <Row label="Trace hash"><code title={recording.trace_hash}>{short(recording.trace_hash)}</code></Row>
      </tbody>
    </table>
  );
}

function ShareActions() {
  const recording = useReplayStore((s) => s.recording);
  const [link, setLink] = useState(null);
  const [message, setMessage] = useState(null);
  const copy = async () => {
    setMessage(null);
    try {
      const made = await linkFor(recording);
      setLink(made);
      try {
        await navigator.clipboard.writeText(made.link);
        setMessage('Copied.');
      } catch {
        setMessage('Could not copy: select the link below and copy it.');
      }
    } catch (e) {
      setMessage(e.message);
    }
  };
  return (
    <div className="field">
      <div className="btn-row">
        <button type="button" className="btn btn--small" onClick={() => downloadRecording(recording)} data-testid="replay-download">Save the file</button>
        <button type="button" className="btn btn--small" onClick={copy} data-testid="replay-copy-link">Copy share link</button>
      </div>
      {link && (
        <>
          <input className="field__input field__input--mono" readOnly value={link.link} onFocus={(e) => e.target.select()} data-testid="replay-share-link" />
          <span className="field__hint">
            Link {formatSize(link.link.length)}.{linkTooLong(link.link.length) ? ' That is too long for many browsers and chat tools: share the file instead.' : ''}
            {link.logOmitted ? ' The session log is left out of the link because not every role agreed to sharing.' : ''}
          </span>
        </>
      )}
      {message && <span className="field__hint">{message}</span>}
    </div>
  );
}

function VerifyResult() {
  const verify = useReplayStore((s) => s.verification);
  if (verify.status === 'idle') return <p className="field__note">Verify asks the service to re-run the recording and compare the trace byte for byte.</p>;
  if (verify.status === 'busy') return <p className="field__note">Verifying with the service…</p>;
  if (verify.status === 'error') return <p className="field__note field__note--bad" data-testid="verify-result" data-ok="error">Could not verify: {verify.message}</p>;
  const r = verify.result;
  const altered = r.stored_trace_hash && r.stored_trace_hash !== r.trace_hash;
  const lines = [];
  if (r.ok) lines.push('Verified: re-running the recording gives the same trace, byte for byte.');
  else if (altered) lines.push('Does not verify: the trace text no longer matches the hash stored with it, so it has been altered.');
  else lines.push('Does not verify: re-running the recording gives a different trace.');
  if (r.first_difference) lines.push(`First difference at line ${r.first_difference.line} of the trace.`);
  if (r.session_ok === false) lines.push('The session log does not match its hash.');
  if (r.consent_ok === false) lines.push('The consent records do not cover the session log.');
  if (r.shareable === false) lines.push('Not every logged role agreed to sharing: share the model run only.');
  return (
    <div className={`verify verify--${r.ok ? 'ok' : 'bad'}`} data-testid="verify-result" data-ok={r.ok ? 'true' : 'false'}>
      {lines.map((l) => <p key={l} className="field__note">{l}</p>)}
      {r.first_difference && (
        <details>
          <summary className="field__note">Expected and actual line</summary>
          <pre className="verify__line">{r.first_difference.expected}</pre>
          <pre className="verify__line">{r.first_difference.actual}</pre>
        </details>
      )}
      {Array.isArray(r.consent_problems) && r.consent_problems.length > 0 && (
        <ul className="field__list">{r.consent_problems.map((p) => <li key={p}>{p}</li>)}</ul>
      )}
      <p className="field__note mono">recomputed {short(r.recomputed_hash)}</p>
    </div>
  );
}

function ServiceLine() {
  const status = useServiceStore((s) => s.status);
  const convert = useServiceStore(canConvert);
  const check = useServiceStore((s) => s.check);
  const [busy, setBusy] = useState(false);
  const text = status === 'up'
    ? `Reachable${convert ? '; it can convert video to MP4 and GIF.' : '; it cannot convert video (no ffmpeg).'}`
    : status === 'down' ? 'Not reachable: Verify and MP4 or GIF export are off. Replay works without it.'
      : 'Not contacted: replay makes no request. Check it to use MP4 or GIF export.';
  return (
    <div className="field">
      <span className="field__note" data-testid="replay-service">{text}</span>
      {status !== 'up' && (
        <button type="button" className="btn btn--small" disabled={busy} data-testid="replay-check-service"
                onClick={async () => { setBusy(true); await check({ explicit: true }); setBusy(false); }}>
          {busy ? 'Checking…' : 'Check the service'}
        </button>
      )}
    </div>
  );
}

function CompareResult() {
  const compare = useReplayStore((s) => s.compare);
  const clear = useReplayStore((s) => s.clearCompare);
  if (!compare) return <p className="field__note">Compare with&hellip; in the bar below the canvas loads a second recording; its lines are drawn dashed.</p>;
  if (compare.error) return <p className="field__note field__note--bad" data-testid="compare-result" data-identical="error">Could not compare with {compare.label}: {compare.error}</p>;
  const { diff } = compare;
  return (
    <div className="field" data-testid="compare-result" data-identical={diff.identical ? 'true' : 'false'} data-first-difference={diff.step ?? ''}>
      <span className="field__note">With <q>{compare.title}</q> ({compare.label}), drawn dashed:</span>
      {diff.identical
        ? <strong>identical{compare.sameHash ? ', the same trace byte for byte' : ': every state matches, though the traces differ elsewhere'}</strong>
        : <strong>first differs at {diff.step < 0 ? 'the start' : `step ${diff.step}`}: {diff.why}</strong>}
      {!compare.sameDiagram && <span className="field__hint">The two recordings are of different diagrams.</span>}
      <button type="button" className="btn btn--small" onClick={clear} data-testid="compare-clear">Stop comparing</button>
    </div>
  );
}

function ConsentSummary() {
  const recording = useReplayStore((s) => s.recording);
  const workshop = recording.workshop;
  const consent = Array.isArray(recording.consent) ? recording.consent : [];
  if (!workshop && !consent.length) return null;
  const roles = [...new Set(consent.map((e) => e.role))].sort();
  return (
    <section className="inspector__section" data-testid="replay-consent">
      <h3 className="panel-title">Session and consent</h3>
      {workshop && (
        <table className="kv kv--readonly kv--details" data-testid="replay-workshop">
          <tbody>
            <Row label="Purpose" testid="replay-purpose">{purposeLabel(workshop.purpose)}</Row>
            {WORKSHOP_FIELDS.filter((f) => workshop[f.key]).map((f) => <Row key={f.key} label={f.label}>{workshop[f.key]}</Row>)}
          </tbody>
        </table>
      )}
      {roles.map((role) => {
        const latest = latestConsent(consent, role);
        const withdrew = consent.some((e) => e.role === role && e.event === 'withdraw');
        const grant = [...consent].reverse().find((e) => e.role === role && e.event === 'grant');
        return (
          <div key={role} className="consent-role" data-testid="replay-consent-role" data-role={role} data-state={latest?.event}>
            <strong>{role}</strong>{' '}
            {latest?.event === 'withdraw'
              ? <span className="tag tag--violation">withdrawn</span>
              : <span className="tag tag--flow">granted</span>}
            {grant && <span className="field__hint"> agreed to {grant.items.join(', ')}{grant.team ? '; confirmed for the whole team' : ''}</span>}
            {withdrew && latest?.event !== 'withdraw' && <span className="field__hint"> (withdrew once, then agreed again)</span>}
          </div>
        );
      })}
    </section>
  );
}

/** The right-hand panel in replay mode: what the recording is, and what can be done with it. */
export default function ReplayPanel() {
  const recording = useReplayStore((s) => s.recording);
  const title = useReplayStore((s) => s.title);
  if (!recording) return <aside className="inspector" />;
  return (
    <aside className="inspector" aria-label="Recording" data-testid="replay-panel">
      <div className="inspector__body">
        <div className="inspector__head"><h2 className="panel-title">Recording</h2></div>
        <p className="replay-title" data-testid="replay-title">{title}</p>
        <Details />
        <ShareActions />
        <section className="inspector__section">
          <h3 className="panel-title">Verify</h3>
          <VerifyResult />
          <ServiceLine />
        </section>
        <section className="inspector__section">
          <h3 className="panel-title">Compare</h3>
          <CompareResult />
        </section>
        <ConsentSummary />
      </div>
    </aside>
  );
}
