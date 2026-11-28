import { useEffect, useState } from 'react';

export function Field({ label, hint, children }) {
  return (
    <label className="field">
      <span className="field__label">{label}</span>
      {children}
      {hint && <span className="field__hint">{hint}</span>}
    </label>
  );
}

export function SelectField({ label, value, options, onChange, hint, testid }) {
  return (
    <Field label={label} hint={hint}>
      <select className="field__input" value={value} onChange={(e) => onChange(e.target.value)} data-testid={testid}>
        {options.map((o) => {
          const [v, text] = Array.isArray(o) ? o : [o, o];
          return <option key={v} value={v}>{text}</option>;
        })}
      </select>
    </Field>
  );
}

/** A string field that writes through on every keystroke (rates, conditions, expressions). */
export function TextField({ label, value, onChange, hint, mono = true, testid, placeholder }) {
  return (
    <Field label={label} hint={hint}>
      <input
        className={`field__input ${mono ? 'field__input--mono' : ''}`}
        value={value}
        placeholder={placeholder}
        spellCheck={false}
        onChange={(e) => onChange(e.target.value)}
        data-testid={testid}
      />
    </Field>
  );
}

const INT_RE = /^-?\d+$/;

/** An integer box: the store only sees whole numbers within `min`; blank means null when allowed. */
export function IntInput({ value, onChange, min = null, allowEmpty = false, placeholder, testid, className = '' }) {
  const shown = value == null ? '' : String(value);
  const [text, setText] = useState(shown);
  useEffect(() => { setText((t) => (t.trim() === shown ? t : shown)); }, [shown]);
  const ok = (t) => (t.trim() === '' ? allowEmpty : INT_RE.test(t.trim()) && (min == null || parseInt(t, 10) >= min));
  return (
    <input
      className={`field__input field__input--num ${ok(text) ? '' : 'field__input--bad'} ${className}`}
      inputMode="numeric"
      value={text}
      placeholder={placeholder}
      data-testid={testid}
      onChange={(e) => {
        const t = e.target.value;
        setText(t);
        if (!ok(t)) return;
        onChange(t.trim() === '' ? null : parseInt(t, 10));
      }}
      onBlur={() => { if (!ok(text)) setText(shown); }}
    />
  );
}

export function IntField({ label, hint, ...rest }) {
  return <Field label={label} hint={hint}><IntInput {...rest} /></Field>;
}

/**
 * An identifier box that commits on Enter or when it loses focus. `onCommit` returns a sentence when
 * the name cannot be used; the box keeps the text and shows the sentence.
 */
export function IdInput({ value, onCommit, testid, className = '' }) {
  const [text, setText] = useState(value);
  const [problem, setProblem] = useState(null);
  useEffect(() => { setText(value); setProblem(null); }, [value]);
  const commit = () => {
    const t = text.trim();
    if (t === value) { setProblem(null); setText(value); return; }
    setProblem(onCommit(t));
  };
  return (
    <span className="id-input">
      <input
        className={`field__input field__input--mono ${problem ? 'field__input--bad' : ''} ${className}`}
        value={text}
        spellCheck={false}
        data-testid={testid}
        onChange={(e) => setText(e.target.value)}
        onBlur={commit}
        onKeyDown={(e) => {
          if (e.key === 'Enter') commit();
          if (e.key === 'Escape') { setText(value); setProblem(null); }
        }}
      />
      {problem && <span className="field__problem">{problem}</span>}
    </span>
  );
}

export function IdField({ label, hint, ...rest }) {
  return <Field label={label} hint={hint}><IdInput {...rest} /></Field>;
}
