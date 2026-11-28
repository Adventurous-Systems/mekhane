// The local library (docs/BUILD_PLAN.md section 9): projects and recordings kept in this browser's
// IndexedDB, on this device only. Nothing goes to the server. Listing reads only the small `items`
// store; the documents themselves, which can be large, sit in `docs` and are read when opened.
//
// Every call rejects with a LibraryUnavailable error when IndexedDB cannot be used (some private
// windows, blocked site data), so the editor can say so and carry on.

const DB_NAME = 'mekhane-library';
const DB_VERSION = 1;

export class LibraryUnavailable extends Error {
  constructor(detail) {
    super(`The browser's storage is not available here${detail ? ` (${detail})` : ''}, so the library cannot be used. Files and share links still work.`);
  }
}

let dbPromise = null;

function openDb() {
  if (dbPromise) return dbPromise;
  dbPromise = new Promise((resolve, reject) => {
    let req;
    try {
      if (typeof indexedDB === 'undefined' || !indexedDB) throw new Error('no IndexedDB');
      req = indexedDB.open(DB_NAME, DB_VERSION);
    } catch (e) {
      reject(new LibraryUnavailable(e?.message));
      return;
    }
    req.onupgradeneeded = () => {
      const db = req.result;
      if (!db.objectStoreNames.contains('items')) db.createObjectStore('items', { keyPath: 'id' });
      if (!db.objectStoreNames.contains('docs')) db.createObjectStore('docs', { keyPath: 'id' });
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(new LibraryUnavailable(req.error?.message));
    req.onblocked = () => reject(new LibraryUnavailable('another tab holds an older version open'));
  });
  dbPromise.catch(() => { dbPromise = null; });
  return dbPromise;
}

/** Run `work(stores)` in one transaction and resolve with its result once the transaction commits. */
async function transact(names, mode, work) {
  const db = await openDb();
  return new Promise((resolve, reject) => {
    let result;
    let tx;
    try {
      tx = db.transaction(names, mode);
      const stores = Object.fromEntries(names.map((n) => [n, tx.objectStore(n)]));
      result = work(stores);
    } catch (e) {
      reject(e instanceof LibraryUnavailable ? e : new Error(`The library could not be used: ${e.message}`));
      return;
    }
    tx.oncomplete = () => resolve(result?.isRequest ? result.value : result);
    tx.onerror = () => reject(new Error(`The library could not be used: ${tx.error?.message || 'unknown error'}`));
    tx.onabort = () => reject(new Error(`The library could not be used: ${tx.error?.message || 'the browser stopped the transaction'}${tx.error?.name === 'QuotaExceededError' ? ' (the browser storage is full)' : ''}`));
  });
}

/** Wrap a request so `transact` resolves with its result. */
function request(req) {
  const box = { isRequest: true, value: undefined };
  req.onsuccess = () => { box.value = req.result; };
  return box;
}

const newId = () => (globalThis.crypto?.randomUUID ? crypto.randomUUID() : `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`);

/** Every item, newest first: `{id, type, title, savedAt, size}`. */
export async function listItems() {
  const items = await transact(['items'], 'readonly', ({ items: store }) => request(store.getAll()));
  return (items || []).sort((a, b) => (a.savedAt < b.savedAt ? 1 : -1));
}

/** Save a project or a recording under `title`; resolves with its listing entry. */
export async function saveItem(type, title, doc) {
  const id = newId();
  const item = { id, type, title, savedAt: new Date().toISOString(), size: JSON.stringify(doc).length };
  await transact(['items', 'docs'], 'readwrite', ({ items, docs }) => {
    items.put(item);
    docs.put({ id, doc });
  });
  return item;
}

export async function loadItem(id) {
  const row = await transact(['docs'], 'readonly', ({ docs }) => request(docs.get(id)));
  if (!row) throw new Error('That item is no longer in the library.');
  return row.doc;
}

export async function renameItem(id, title) {
  const item = await transact(['items'], 'readonly', ({ items }) => request(items.get(id)));
  if (!item) throw new Error('That item is no longer in the library.');
  await transact(['items'], 'readwrite', ({ items }) => { items.put({ ...item, title }); });
}

export async function deleteItem(id) {
  await transact(['items', 'docs'], 'readwrite', ({ items, docs }) => {
    items.delete(id);
    docs.delete(id);
  });
}
