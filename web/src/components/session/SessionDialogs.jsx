import { useEffect, useState } from 'react';
import useSessionStore, { fillWording, WORKSHOP_FIELDS } from '../../stores/sessionStore';

function Modal({ title, children, onClose, testid, labelledBy }) {
  useEffect(() => {
    const esc = (e) => { if (e.key === 'Escape' && onClose) onClose(); };
    document.addEventListener('keydown', esc);
    return () => document.removeEventListener('keydown', esc);
  }, [onClose]);
  return (
    <div className="modal" role="presentation">
      <div className="modal__box" role="dialog" aria-modal="true" aria-labelledby={labelledBy} data-testid={testid}>
        {title && <h2 className="modal__title" id={labelledBy}>{title}</h2>}
        {children}
      </div>
    </div>
  );
}

/** Asked once, when logging is first switched on: the details the consent wording names. */
export function WorkshopDialog() {
  const open = useSessionStore((s) => s.workshopOpen);
  const saved = useSessionStore((s) => s.workshop);
  const save = useSessionStore((s) => s.saveWorkshop);
  const cancel = useSessionStore((s) => s.cancelWorkshop);
  const [form, setForm] = useState({});
  const [problem, setProblem] = useState(null);
  useEffect(() => { if (open) { setForm(saved || {}); setProblem(null); } }, [open, saved]);
  if (!open) return null;
  const submit = (e) => {
    e.preventDefault();
    setProblem(save(form));
  };
  return (
    <Modal title="Workshop details" onClose={cancel} testid="workshop-dialog" labelledBy="workshop-dialog-title">
      <form className="modal__form" onSubmit={submit}>
        <p className="field__note">
          Before any action is logged, each role is shown the consent wording, which names these details. Logging
          stays off until they are filled in.
        </p>
        {WORKSHOP_FIELDS.map((f) => (
          <label key={f.key} className="field">
            <span className="field__label">{f.label}{f.required ? ' (required)' : ' (optional)'}</span>
            <input className="field__input" value={form[f.key] || ''} required={f.required} maxLength={f.key.endsWith('date') || f.key.endsWith('deadline') ? 100 : 200}
                   onChange={(e) => setForm((x) => ({ ...x, [f.key]: e.target.value }))} data-testid={`workshop-${f.key}`} />
            {f.hint && <span className="field__hint">{f.hint}</span>}
          </label>
        ))}
        <p className="field__hint">A blank optional field shows in the wording as [not stated].</p>
        {problem && <p className="field__problem" role="alert">{problem}</p>}
        <div className="modal__buttons">
          <button type="button" className="btn" onClick={cancel} data-testid="workshop-cancel">Cancel</button>
          <button type="submit" className="btn btn--primary" data-testid="workshop-save">Save and start logging</button>
        </div>
      </form>
    </Modal>
  );
}

/**
 * The consent wording for one role, from GET /api/consent, word for word with the workshop details
 * filled in. Agree is enabled once every required statement is ticked.
 */
export function ConsentDialog() {
  const role = useSessionStore((s) => s.consentFor);
  const wording = useSessionStore((s) => s.wording);
  const wordingError = useSessionStore((s) => s.wordingError);
  const workshop = useSessionStore((s) => s.workshop);
  const grant = useSessionStore((s) => s.grant);
  const decline = useSessionStore((s) => s.decline);
  const close = useSessionStore((s) => s.closeConsent);
  const [ticked, setTicked] = useState({});
  const [team, setTeam] = useState(false);
  useEffect(() => { setTicked({}); setTeam(false); }, [role]);
  if (!role) return null;

  if (!wording) {
    return (
      <Modal title="Consent for this role" onClose={close} testid="consent-dialog" labelledBy="consent-dialog-title">
        <p className="field__note">{wordingError || 'Loading the consent wording…'}</p>
        <div className="modal__buttons"><button type="button" className="btn" onClick={close}>Close</button></div>
      </Modal>
    );
  }
  const text = wording.text;
  const items = text.items || [];
  const ready = items.filter((i) => i.required).every((i) => ticked[i.key]);
  const fill = (t) => fillWording(t, workshop);
  return (
    <Modal onClose={close} testid="consent-dialog" labelledBy="consent-dialog-title">
      <p className="consent__role">For the role <strong data-testid="consent-role">{role}</strong></p>
      <h2 className="modal__title" id="consent-dialog-title">{fill(text.title)}</h2>
      <div className="consent__text">
        {(text.sections || []).map((sec, i) => (
          // Sections have no id; their order is the wording's.
          <p key={i}>{sec.heading && <strong>{fill(sec.heading)}: </strong>}{fill(sec.text)}</p>
        ))}
      </div>
      <fieldset className="consent__items">
        <legend>Statements</legend>
        {items.map((item) => (
          <label key={item.key} className="consent__item">
            <input type="checkbox" checked={!!ticked[item.key]} onChange={(e) => setTicked((t) => ({ ...t, [item.key]: e.target.checked }))}
                   data-testid={`consent-item-${item.key}`} />
            <span><em>{item.required ? '(Required)' : '(Optional)'}</em> {fill(item.text)}</span>
          </label>
        ))}
        <label className="consent__item consent__item--team">
          <input type="checkbox" checked={team} onChange={(e) => setTeam(e.target.checked)} data-testid="consent-team" />
          <span><em>For a team:</em> {fill(text.team)}</span>
        </label>
      </fieldset>
      <p className="field__hint mono">Wording version {wording.version}, fingerprint {String(wording.text_hash).slice(0, 16)}…</p>
      <div className="modal__buttons">
        <button type="button" className="btn" onClick={decline} data-testid="consent-decline">{text.decline}</button>
        <button type="button" className="btn btn--primary" disabled={!ready} data-testid="consent-agree"
                onClick={() => grant(items.filter((i) => ticked[i.key]).map((i) => i.key), team)}>
          {text.agree}
        </button>
      </div>
    </Modal>
  );
}
