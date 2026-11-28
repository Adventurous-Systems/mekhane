// Thin fetch wrapper for the mekhane service (docs/BUILD_PLAN.md sections 5 and 9).
//
// Replay mode locks the wrapper: while it is locked, a request is refused before it is sent unless
// the caller passes `allowLocked`, which only the explicit Verify, Check service and video conversion
// buttons do. This is the backstop behind "replay makes no request to /api".

export class ApiError extends Error {
  constructor(message, { status = null, errors = [], unreachable = false, locked = false } = {}) {
    super(message);
    this.status = status;
    this.errors = errors;
    this.unreachable = unreachable;
    this.locked = locked;
  }
}

let lockReason = null;

/** Refuse every request that does not pass `allowLocked`, giving `reason`; null lifts the lock. */
export function lockApi(reason) { lockReason = reason || null; }
export const apiLocked = () => lockReason !== null;

function guard(allowLocked) {
  if (lockReason && !allowLocked) throw new ApiError(lockReason, { locked: true });
}

const locString = (loc) => (Array.isArray(loc) ? loc.filter((p) => p !== 'body').join('.') : String(loc ?? ''));

/** Diagram errors arrive as {"errors": [{loc, msg}]}; FastAPI's own request errors as {"detail": [...]}. */
export function normaliseErrors(body) {
  const list = Array.isArray(body?.errors) ? body.errors : Array.isArray(body?.detail) ? body.detail : [];
  return list.map((e) => ({ loc: locString(e?.loc), msg: String(e?.msg ?? e?.message ?? JSON.stringify(e)) }));
}

/** Turn a failed response into an ApiError carrying the service's own sentences. */
function errorFrom(res, data) {
  // The Vite proxy answers 500 with an empty body when nothing listens on port 8000.
  if (res.status >= 500 && data === null) {
    return new ApiError(`The service is unreachable or failed (HTTP ${res.status}).`, { status: res.status, unreachable: true });
  }
  const errors = normaliseErrors(data);
  const detail = typeof data?.detail === 'string' ? data.detail : null;
  let message;
  if (errors.length === 1 && !errors[0].loc) message = errors[0].msg;
  else if (errors.length) message = `The service rejected the request with ${errors.length} error${errors.length === 1 ? '' : 's'}.`;
  else message = detail || `The service answered HTTP ${res.status}.`;
  return new ApiError(message, { status: res.status, errors: errors.length ? errors : [{ loc: '', msg: message }] });
}

async function send(path, opts) {
  try {
    return await fetch(path, opts);
  } catch {
    throw new ApiError('The service did not answer.', { unreachable: true });
  }
}

const parseJson = (text) => { try { return text ? JSON.parse(text) : null; } catch { return null; } };

/** GET (no body) or POST a JSON body, and return the JSON answer. */
export async function api(path, body, { allowLocked = false } = {}) {
  guard(allowLocked);
  const opts = body === undefined
    ? { headers: { Accept: 'application/json' } }
    : { method: 'POST', headers: { 'Content-Type': 'application/json', Accept: 'application/json' }, body: JSON.stringify(body) };
  const res = await send(path, opts);
  const data = parseJson(await res.text());
  if (!res.ok) throw errorFrom(res, data);
  if (data === null) throw new ApiError('The service sent a response that is not JSON.', { status: res.status });
  return data;
}

/** POST raw bytes and return the answer as a Blob (video conversion). Errors are JSON. */
export async function apiBlob(path, blob, contentType, { allowLocked = false } = {}) {
  guard(allowLocked);
  const res = await send(path, { method: 'POST', headers: { 'Content-Type': contentType }, body: blob });
  if (!res.ok) throw errorFrom(res, parseJson(await res.text()));
  return res.blob();
}
