// Items in the inspector (docs/semantics.md, section 16): the diagram's item types, the items a pool
// starts with, what a connection takes and sets, and the items a pool holds at the step on show.

import { useEffect, useMemo, useState } from 'react';
import useDiagramStore from '../stores/diagramStore';
import useRunStore from '../stores/runStore';
import { ID_RE, ITEM_ID_RE, TYPE_RE, itemTypeOf, splitValues } from '../lib/model';
import { itemsAt } from '../lib/items';
import { SelectField, TextField } from './fields';

const PAGE = 200;
const bad = (ok) => (ok ? '' : 'field__input--bad');

/**
 * Search and pages over a long list of items. `texts(entry)` gives the strings a search looks in (an
 * id and attribute values); a search matches when every word of it is found in one of them, ignoring
 * case. Returns the entries on the current page and the controls to show above the table.
 */
function useItemPages(entries, texts, testid) {
  const [query, setQuery] = useState('');
  const [page, setPage] = useState(0);
  const words = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const matching = useMemo(() => (words.length
    ? entries.filter((e) => {
      const hay = texts(e).map((t) => String(t).toLowerCase());
      return words.every((w) => hay.some((h) => h.includes(w)));
    })
    : entries), [entries, query]);
  const pages = Math.max(1, Math.ceil(matching.length / PAGE));
  const at = Math.min(page, pages - 1);
  useEffect(() => { if (page !== at) setPage(at); }, [page, at]);
  const shown = matching.slice(at * PAGE, (at + 1) * PAGE);
  const needed = entries.length > PAGE || query !== '';
  const controls = needed ? (
    <div className="item-pages" data-testid={`${testid}-pages`}>
      <input className="field__input" type="search" value={query} placeholder="Search ids and attributes" aria-label="Search the items"
             data-testid={`${testid}-search`} onChange={(e) => { setQuery(e.target.value); setPage(0); }} />
      <span className="field__hint" data-testid={`${testid}-range`}>
        {matching.length === 0
          ? `No item matches, of ${entries.length}.`
          : `${at * PAGE + 1} to ${at * PAGE + shown.length} of ${matching.length}${words.length ? ` matching, of ${entries.length}` : ''}`}
      </span>
      {pages > 1 && (
        <span className="item-pages__buttons">
          <button type="button" className="btn btn--small" disabled={at === 0} onClick={() => setPage(at - 1)} data-testid={`${testid}-prev`}>Previous</button>
          <button type="button" className="btn btn--small" disabled={at >= pages - 1} onClick={() => setPage(at + 1)} data-testid={`${testid}-next`}>Next</button>
        </span>
      )}
    </div>
  ) : null;
  return { shown, controls };
}

function Cell({ value, onChange, ok = true, placeholder, testid, title }) {
  return (
    <input className={`field__input field__input--mono ${bad(ok)}`} value={value ?? ''} placeholder={placeholder} spellCheck={false}
           title={title} data-testid={testid} onChange={(e) => onChange(e.target.value)} />
  );
}

function Pick({ value, options, onChange, testid, label }) {
  return (
    <select className="field__input" value={value} aria-label={label} data-testid={testid} onChange={(e) => onChange(e.target.value)}>
      {options.map((o) => {
        const [v, text] = Array.isArray(o) ? o : [o, o];
        return <option key={v} value={v}>{text}</option>;
      })}
    </select>
  );
}

// ---------------------------------------------------------------- diagram settings: types

const DEFAULT_HINT = { int: '0', enum: 'first value', string: 'empty' };

function TypeEditor({ type, index, onChange, onRemove }) {
  const attrs = type.attributes;
  const setAttr = (k, patch) => onChange({ attributes: attrs.map((a, j) => (j === k ? { ...a, ...patch } : a)) });
  const names = attrs.map((a) => a.name);
  return (
    <fieldset className="leg" data-testid={`type-${type.name}`}>
      <legend>Type</legend>
      <div className="item-row">
        <Cell value={type.name} ok={TYPE_RE.test(type.name)} onChange={(v) => onChange({ name: v })} testid={`type-${index}-name`}
              title="The name connections and pools use for this type" />
        <Pick value={type.kind} label="Kind of type" testid={`type-${index}-kind`} onChange={(v) => onChange({ kind: v })}
              options={[['item', 'items'], ['fungible', 'an amount']]} />
        <button type="button" className="btn btn--icon" title="Remove this type" onClick={onRemove}>&times;</button>
      </div>
      {type.kind === 'item' && (
        <>
          {attrs.map((a, k) => (
            <div className="attr" key={k} data-testid={`type-${index}-attr-${k}`}>
              <div className="item-row">
                <Cell value={a.name} ok={ID_RE.test(a.name) && names.indexOf(a.name) === k} onChange={(v) => setAttr(k, { name: v })}
                      testid={`type-${index}-attr-${k}-name`} title="The attribute's name. A filter reads it as @name." />
                <Pick value={a.type} label="Kind of attribute" testid={`type-${index}-attr-${k}-type`} onChange={(v) => setAttr(k, { type: v })}
                      options={[['int', 'number'], ['enum', 'one of a list'], ['string', 'text']]} />
                <button type="button" className="btn btn--icon" title="Remove this attribute" onClick={() => onChange({ attributes: attrs.filter((_, j) => j !== k) })}>&times;</button>
              </div>
              <div className={a.type === 'enum' ? 'attr__more attr__more--enum' : 'attr__more'}>
                {a.type === 'enum' && (
                  <label className="attr__label">values, in order
                    <Cell value={a.values} ok={splitValues(a.values).length > 0} placeholder="a, b, c" onChange={(v) => setAttr(k, { values: v })} testid={`type-${index}-attr-${k}-values`}
                          title="Separated by commas. A filter and an order rank an item by this order." />
                  </label>
                )}
                <label className="attr__label">default
                  <Cell value={a.default} placeholder={DEFAULT_HINT[a.type]} onChange={(v) => setAttr(k, { default: v })} testid={`type-${index}-attr-${k}-default`} />
                </label>
              </div>
            </div>
          ))}
          <button type="button" className="btn btn--small" data-testid={`type-${index}-add-attr`}
                  onClick={() => onChange({ attributes: [...attrs, { name: `attr_${attrs.length + 1}`, type: 'int', values: '', default: '' }] })}>
            Add an attribute
          </button>
        </>
      )}
    </fieldset>
  );
}

/** The diagram's declared resource types, and whether a run follows each item or only counts. */
export function ItemTypes() {
  const types = useDiagramStore((s) => s.types);
  const itemsMode = useDiagramStore((s) => s.itemsMode);
  const setTypes = useDiagramStore((s) => s.setTypes);
  const setItemsMode = useDiagramStore((s) => s.setItemsMode);
  const hasItems = types.some((t) => t.kind === 'item');
  const fresh = () => {
    for (let i = 1; ; i += 1) if (!types.some((t) => t.name === `item_${i}`)) return `item_${i}`;
  };
  return (
    <div className="field" data-testid="item-types">
      <span className="field__label">Item types</span>
      {types.map((t, i) => (
        <TypeEditor key={i} type={t} index={i}
                    onChange={(patch) => setTypes(types.map((x, j) => (j === i ? { ...x, ...patch } : x)))}
                    onRemove={() => setTypes(types.filter((_, j) => j !== i))} />
      ))}
      {!types.length && (
        <span className="field__hint">None. A type that is not declared here is an amount. Declare an item type to follow each unit, with its own id and attributes, as it moves.</span>
      )}
      <button type="button" className="btn btn--small" data-testid="add-type"
              onClick={() => setTypes([...types, { name: fresh(), kind: 'item', attributes: [] }])}>
        Add an item type
      </button>
      {hasItems && (
        <SelectField label="Items in a run" value={itemsMode} onChange={setItemsMode} testid="items-mode"
                     options={[['tracked', 'tracked: follow each item'], ['counted', 'counted: amounts only']]}
                     hint="Counted is for large sweeps. It gives the same amounts, and is refused when a connection has a filter." />
      )}
    </div>
  );
}

// ---------------------------------------------------------------- a pool's initial items

function freshItemId(taken, stem) {
  for (let i = 1; ; i += 1) if (!taken.has(`${stem}${i}`)) return `${stem}${i}`;
}

/** The list of items a pool starts with, for one item type: an id and the attributes of each. */
export function InitialItems({ poolId, row, itemType, onChange }) {
  const items = row.items;
  const everyId = useDiagramStore((s) => s.nodes
    .flatMap((n) => (n.type === 'pool' ? n.data.initial : []))
    .flatMap((r) => (Array.isArray(r.items) ? r.items.map((it) => it.id) : []))
    .join('\n'));
  const counts = useMemo(() => {
    const c = new Map();
    for (const id of everyId ? everyId.split('\n') : []) c.set(id, (c.get(id) || 0) + 1);
    return c;
  }, [everyId]);
  const set = (i, patch) => onChange(items.map((it, j) => (j === i ? { ...it, ...patch } : it)));
  const attrs = itemType.attributes;
  const entries = useMemo(() => items.map((it, i) => [it, i]), [items]);
  const { shown, controls } = useItemPages(entries, ([it]) => [it.id, ...Object.values(it.attrs || {})], `initial-items-${row.type}`);
  return (
    <div className="item-list" data-testid={`initial-items-${row.type}`}>
      <span className="field__label">Items of type <span className="mono">{row.type}</span> at the start</span>
      {controls}
      {shown.length > 0 && (
        <div className="table-scroll">
          <table className="kv kv--items">
            <thead><tr><th>Id</th>{attrs.map((a) => <th key={a.name} className="mono">{a.name}</th>)}<th aria-label="Remove" /></tr></thead>
            <tbody>
              {shown.map(([it, i]) => (
                <tr key={i}>
                  <td><Cell value={it.id} ok={ITEM_ID_RE.test(it.id) && counts.get(it.id) === 1} onChange={(v) => set(i, { id: v })} testid={`initial-item-${i}-id`}
                            title="Letters, digits and _ $ . -, at most 64, unique in the diagram. An IFC GlobalId fits." /></td>
                  {attrs.map((a) => (
                    <td key={a.name}>
                      {a.type === 'enum'
                        ? <Pick value={it.attrs[a.name] ?? ''} label={a.name} testid={`initial-item-${i}-${a.name}`}
                                options={[['', '(default)'], ...splitValues(a.values)]} onChange={(v) => set(i, { attrs: { ...it.attrs, [a.name]: v } })} />
                        : <Cell value={it.attrs[a.name] ?? ''} placeholder={a.default === '' ? DEFAULT_HINT[a.type] : a.default} testid={`initial-item-${i}-${a.name}`}
                                onChange={(v) => set(i, { attrs: { ...it.attrs, [a.name]: v } })} />}
                    </td>
                  ))}
                  <td><button type="button" className="btn btn--icon" title="Remove this item" onClick={() => onChange(items.filter((_, j) => j !== i))}>&times;</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <button type="button" className="btn btn--small" data-testid={`add-item-${row.type}`}
              onClick={() => onChange([...items, { id: freshItemId(new Set(counts.keys()), `${poolId}_`), attrs: {} }])}>
        Add an item
      </button>
      <span className="field__hint">A blank attribute takes its default. The pool starts in order of id.</span>
    </div>
  );
}

// ---------------------------------------------------------------- what a connection takes and sets

/**
 * `filter`, `order` and `set` for a resource connection or a trader leg whose type is an item type.
 * `data` holds the three; `fromPool` says whether the items come out of a pool, the only place a
 * filter or an order is allowed.
 */
export function ItemSelection({ data, update, itemType, fromPool, testid = 'selection' }) {
  const names = itemType.attributes.map((a) => a.name);
  const order = data.order || [];
  const sets = data.set || [];
  const setOrder = (i, patch) => update({ order: order.map((k, j) => (j === i ? { ...k, ...patch } : k)) });
  const setSet = (i, patch) => update({ set: sets.map((k, j) => (j === i ? { ...k, ...patch } : k)) });
  const first = names[0] || '';
  return (
    <div className="inspector__section" data-testid={testid}>
      <span className="field__label">Items of type <span className="mono">{itemType.name}</span></span>
      {fromPool ? (
        <TextField label="Filter" value={data.filter || ''} onChange={(v) => update({ filter: v })} testid={`${testid}-filter`}
                   placeholder="every item"
                   hint="Which items may move. @name reads an attribute; text goes in single quotes, for example @grade <= 'b' and @storey >= 1." />
      ) : <p className="field__note">A filter or an order needs a connection that starts at a pool.</p>}
      {fromPool && (
        <div className="field">
          <span className="field__label">Order</span>
          {order.map((k, i) => (
            <div className="item-row" key={i}>
              <Pick value={k.by} options={names.includes(k.by) ? names : [k.by, ...names]} label="Order by" testid={`${testid}-order-${i}-by`} onChange={(v) => setOrder(i, { by: v })} />
              <Pick value={k.dir} options={[['asc', 'lowest first'], ['desc', 'highest first']]} label="Direction" testid={`${testid}-order-${i}-dir`} onChange={(v) => setOrder(i, { dir: v })} />
              <button type="button" className="btn btn--icon" title="Remove this key" onClick={() => update({ order: order.filter((_, j) => j !== i) })}>&times;</button>
            </div>
          ))}
          <button type="button" className="btn btn--small" disabled={!first} data-testid={`${testid}-add-order`}
                  onClick={() => update({ order: [...order, { by: first, dir: 'asc' }] })}>Add an order key</button>
          <span className="field__hint">Without an order, items leave in the order they arrived. Ties keep that order.</span>
        </div>
      )}
      <div className="field">
        <span className="field__label">Set on the way</span>
        {sets.map((k, i) => {
          const decl = itemType.attributes.find((a) => a.name === k.attr);
          return (
            <div className="item-row" key={i}>
              <Pick value={k.attr} options={names.includes(k.attr) ? names : [k.attr, ...names]} label="Attribute" testid={`${testid}-set-${i}-attr`} onChange={(v) => setSet(i, { attr: v })} />
              {decl?.type === 'enum'
                ? <Pick value={k.value} options={splitValues(decl.values).includes(k.value) ? splitValues(decl.values) : [k.value, ...splitValues(decl.values)]}
                        label="Value" testid={`${testid}-set-${i}-value`} onChange={(v) => setSet(i, { value: v })} />
                : <Cell value={k.value} placeholder={decl?.type === 'int' ? 'expression' : 'text'} testid={`${testid}-set-${i}-value`} onChange={(v) => setSet(i, { value: v })} />}
              <button type="button" className="btn btn--icon" title="Remove this value" onClick={() => update({ set: sets.filter((_, j) => j !== i) })}>&times;</button>
            </div>
          );
        })}
        <button type="button" className="btn btn--small" disabled={!first} data-testid={`${testid}-add-set`}
                onClick={() => {
                  const decl = itemType.attributes[0];
                  const value = decl.type === 'enum' ? (splitValues(decl.values)[0] || '') : decl.type === 'int' ? '0' : '';
                  update({ set: [...sets, { attr: first, value }] });
                }}>Set an attribute</button>
        <span className="field__hint">Applied to every item that moves along here. A number takes an expression; it cannot read the item.</span>
      </div>
    </div>
  );
}

/** The item type a connection or leg carries, or undefined when its type is an amount. */
export function useItemType(typeName) {
  const types = useDiagramStore((s) => s.types);
  return itemTypeOf(types, typeName || '_');
}

// ---------------------------------------------------------------- the items a pool holds

const showAttrs = (attrs) => Object.entries(attrs || {}).map(([k, v]) => `${k}=${v === '' ? "''" : v}`).join(', ');

/** The items in a pool, or waiting in a delay, at the step on show, in pool order. */
export function HeldItems({ id, kind }) {
  const history = useRunStore((s) => s.history);
  const eventsByStep = useRunStore((s) => s.eventsByStep);
  const display = useRunStore((s) => s.display);
  const kindsKey = useDiagramStore((s) => s.nodes.map((n) => `${n.id}:${n.type}`).join(' '));
  const index = display?.index;
  const records = useMemo(() => {
    if (index === undefined || index === null) return null;
    const kinds = Object.fromEntries(kindsKey.split(' ').filter(Boolean).map((k) => k.split(':')));
    return itemsAt(history, eventsByStep, index, kinds);
  }, [history, eventsByStep, index, kindsKey]);
  const ids = useMemo(() => {
    if (!display || display.held === undefined) return [];
    return kind === 'delay' ? (display.queued?.[id] || []) : Object.values(display.held?.[id] || {}).flat();
  }, [display, kind, id]);
  const { shown, controls } = useItemPages(ids, (item) => {
    const r = records?.get(item);
    return [item, r?.type ?? '', ...Object.values(r?.attrs || {})];
  }, `held-${id}`);
  if (!display || !records || display.held === undefined) return null;
  const where = kind === 'delay' ? 'Items waiting' : 'Items held';
  return (
    <div className="field" data-testid={`held-${id}`} data-count={ids.length}>
      <span className="field__label">{where} {display.step < 0 ? 'at the start' : `after step ${display.step}`}: {ids.length}</span>
      {controls}
      {shown.length > 0 && (
        <div className="table-scroll">
          <table className="kv kv--readonly kv--items">
            <thead><tr><th>Id</th><th>Type</th><th>Attributes</th></tr></thead>
            <tbody>
              {shown.map((item) => {
                const r = records.get(item);
                return (
                  <tr key={item} data-testid="held-item" data-id={item}>
                    <td className="mono">{item}</td>
                    <td className="mono">{r?.type ?? ''}</td>
                    <td className="mono">{showAttrs(r?.attrs)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
