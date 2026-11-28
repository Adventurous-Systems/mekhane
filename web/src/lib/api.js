// Thin fetch wrapper for the stateless mekhane service (docs/BUILD_PLAN.md section 5).

export class ApiError extends Error {
  constructor(message, { status = null, errors = [], unreachable = false } = {}) {
    super(message);
    this.status = status;
    this.errors = errors;
    this.unreachable = unreachable;
  }
}

const locString = (loc) => (Array.isArray(loc) ? loc.filter((p) => p !== 'body').join('.') : String(loc ?? ''));

/** Diagram errors arrive as {"errors": [{loc, msg}]}; FastAPI's own request errors as {"detail": [...]}. */
export function normaliseErrors(body) {
  const list = Array.isArray(body?.errors) ? body.errors : Array.isArray(body?.detail) ? body.detail : [];
  return list.map((e) => ({ loc: locString(e?.loc), msg: String(e?.msg ?? e?.message ?? JSON.stringify(e)) }));
}

export async function api(path, body) {
  const opts = body === undefined
    ? { headers: { Accept: 'application/json' } }
    : { method: 'POST', headers: { 'Content-Type': 'application/json', Accept: 'application/json' }, body: JSON.stringify(body) };
  let res;
  try {
    res = await fetch(path, opts);
  } catch {
    throw new ApiError('The service did not answer.', { unreachable: true });
  }
  const text = await res.text();
  let data = null;
  try { data = text ? JSON.parse(text) : null; } catch { data = null; }
  if (!res.ok) {
    // The Vite proxy answers 500 with an empty body when nothing listens on port 8000.
    if (res.status >= 500 && data === null) {
      throw new ApiError(`The service is unreachable or failed (HTTP ${res.status}).`, { status: res.status, unreachable: true });
    }
    const errors = normaliseErrors(data);
    const detail = typeof data?.detail === 'string' ? data.detail : null;
    const message = errors.length
      ? `The service rejected the request with ${errors.length} error${errors.length === 1 ? '' : 's'}.`
      : detail || `The service answered HTTP ${res.status}.`;
    throw new ApiError(message, { status: res.status, errors: errors.length ? errors : [{ loc: '', msg: message }] });
  }
  if (data === null) throw new ApiError('The service sent a response that is not JSON.', { status: res.status });
  return data;
}
