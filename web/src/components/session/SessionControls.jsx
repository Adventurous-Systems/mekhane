import { useEffect, useRef, useState } from 'react';
import useSessionStore, { latestConsent, loggingState, purposeLabel, WORKSHOP_FIELDS } from '../../stores/sessionStore';

/** A free-text role name that takes effect on Enter or when the box loses focus. */
function RoleInput() {
  const role = useSessionStore((s) => s.role);
  const setRole = useSessionStore((s) => s.setRole);
  const [text, setText] = useState(role);
  useEffect(() => { setText(role); }, [role]);
  return (
    <label className="runbar__group" title="The role acting now, for example Hub A. Choose a name that does not identify anyone.">
      <span className="runbar__label">Role</span>
      <input className="field__input runbar__role" value={text} maxLength={100} placeholder="Hub A" data-testid="session-role"
             onChange={(e) => setText(e.target.value)} onBlur={() => setRole(text)}
             onKeyDown={(e) => { if (e.key === 'Enter') setRole(text); if (e.key === 'Escape') setText(role); }} />
    </label>
  );
}

function Badge() {
  const s = useSessionStore();
  const state = loggingState(s);
  const text = {
    on: `Logging actions as ${s.role}`,
    norole: 'Logging is on: type a role name. Nothing is logged until that role agrees.',
    asking: `Asking ${s.role} for consent…`,
    not: `Not logging ${s.role}`,
  }[state.kind];
  if (!text) return null;
  return (
    <span className={`log-badge log-badge--${state.kind}`} role="status" data-testid="logging-badge" data-state={state.kind}>
      {state.kind === 'on' && <span className="log-badge__dot" aria-hidden="true" />}
      {text}
    </span>
  );
}

function SessionMenu() {
  const [open, setOpen] = useState(false);
  const ref = useRef(null);
  const entries = useSessionStore((s) => s.entries);
  const consent = useSessionStore((s) => s.consent);
  const workshop = useSessionStore((s) => s.workshop);
  const declined = useSessionStore((s) => s.declined);
  const withdraw = useSessionStore((s) => s.withdraw);
  const askConsent = useSessionStore((s) => s.askConsent);
  const clear = useSessionStore((s) => s.clear);

  useEffect(() => {
    if (!open) return undefined;
    const close = (e) => { if (ref.current && !ref.current.contains(e.target)) setOpen(false); };
    document.addEventListener('mousedown', close);
    return () => document.removeEventListener('mousedown', close);
  }, [open]);

  const roles = [...new Set([...consent.map((e) => e.role), ...declined])].sort();
  return (
    <div className="menu" ref={ref}>
      <button type="button" className="btn btn--small" aria-expanded={open} onClick={() => setOpen((o) => !o)} data-testid="session-menu">
        Session log ({entries.length})
      </button>
      {open && (
        <div className="menu__list menu__list--up menu__list--wide" data-testid="session-panel">
          {workshop ? (
            <table className="kv kv--readonly kv--details">
              <tbody>
                <tr><td className="muted">Purpose</td><td>{purposeLabel(workshop.purpose)}</td></tr>
                {WORKSHOP_FIELDS.filter((f) => workshop[f.key]).map((f) => (
                  <tr key={f.key}><td className="muted">{f.label}</td><td>{workshop[f.key]}</td></tr>
                ))}
              </tbody>
            </table>
          ) : <p className="menu__note">No session details yet. Switch on Log session to enter them.</p>}
          <p className="menu__note">{entries.length} action{entries.length === 1 ? '' : 's'} logged. A recording saved now carries them, with the consent records.</p>
          {roles.map((role) => {
            const latest = latestConsent(consent, role);
            const state = latest?.event === 'grant' ? `agreed to ${latest.items.join(', ')}${latest.team ? ', for the team' : ''}`
              : latest?.event === 'withdraw' ? 'withdrawn' : 'declined; nothing logged';
            const count = entries.filter((e) => e.role === role).length;
            return (
              <div key={role} className="session-role" data-testid="session-role-row" data-role={role}>
                <span><strong>{role}</strong> <span className="muted">{state} · {count} logged</span></span>
                {latest?.event === 'grant'
                  ? <button type="button" className="btn btn--small btn--danger" onClick={() => withdraw(role)} data-testid="session-withdraw">Withdraw {role}</button>
                  : <button type="button" className="btn btn--small" onClick={() => { setOpen(false); askConsent(role); }}>Ask again</button>}
              </div>
            );
          })}
          <div className="btn-row">
            <button type="button" className="btn btn--small btn--danger" disabled={!workshop && !entries.length && !consent.length}
                    onClick={() => { if (window.confirm('Forget the session log, the consent records and the workshop details? Recordings already saved keep theirs.')) { clear(); setOpen(false); } }}>
              Clear the session
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

/** Log session: the switch, the role, a plain indicator of what is being logged, and withdrawal. */
export default function SessionControls() {
  const logging = useSessionStore((s) => s.logging);
  const role = useSessionStore((s) => s.role);
  const setLogging = useSessionStore((s) => s.setLogging);
  const withdraw = useSessionStore((s) => s.withdraw);
  const askConsent = useSessionStore((s) => s.askConsent);
  // A primitive from the selector: zustand compares snapshots by identity.
  const kind = useSessionStore((s) => loggingState(s).kind);
  return (
    <div className="runbar__group runbar__session" data-testid="session-controls">
      <label className="runbar__check" title="Record each human action with the time, the role and the step, for workshops">
        <input type="checkbox" checked={logging} onChange={(e) => setLogging(e.target.checked)} data-testid="session-toggle" />
        Log session
      </label>
      {logging && <RoleInput />}
      <Badge />
      {kind === 'on' && (
        <button type="button" className="btn btn--small btn--danger" onClick={() => withdraw(role)} data-testid="withdraw-role"
                title="Stop logging this role and delete everything logged under it">Withdraw {role}</button>
      )}
      {kind === 'not' && (
        <button type="button" className="btn btn--small" onClick={() => askConsent(role)} data-testid="ask-consent">Ask {role} for consent</button>
      )}
      <SessionMenu />
    </div>
  );
}
