// Share by link (docs/BUILD_PLAN.md section 9): the recording, compressed with deflate-raw and
// base64url-encoded, after `#rec=` in the URL fragment. A fragment never reaches a server.

export const FRAGMENT = '#rec=';

/** Above this a link is unreliable in browsers, mail and chat tools; share the file instead. */
export const LINK_LIMIT = 1.5e6;

export const linkSupported = () => typeof CompressionStream !== 'undefined' && typeof DecompressionStream !== 'undefined';

function toBase64url(bytes) {
  let bin = '';
  const CHUNK = 0x8000;
  for (let i = 0; i < bytes.length; i += CHUNK) bin += String.fromCharCode.apply(null, bytes.subarray(i, i + CHUNK));
  return btoa(bin).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

function fromBase64url(text) {
  const b64 = text.replace(/-/g, '+').replace(/_/g, '/');
  const bin = atob(b64 + '='.repeat((4 - (b64.length % 4)) % 4));
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i += 1) bytes[i] = bin.charCodeAt(i);
  return bytes;
}

const pipe = async (bytes, transform) => new Uint8Array(await new Response(new Blob([bytes]).stream().pipeThrough(transform)).arrayBuffer());

// When the session log is left out of a link (not every role agreed to sharing), the link says so
// after the payload, as `&log=omitted`. The flag lives in the link only: the recording format allows
// no extra fields, and base64url never contains `&`.
const OMITTED = 'log=omitted';

/** The link for a recording, on the current origin and path. */
export async function shareLink(recording, { logOmitted = false } = {}) {
  if (!linkSupported()) throw new Error('This browser cannot compress a share link (no CompressionStream). Share the file instead.');
  const packed = await pipe(new TextEncoder().encode(JSON.stringify(recording)), new CompressionStream('deflate-raw'));
  return `${window.location.origin}${window.location.pathname}${FRAGMENT}${toBase64url(packed)}${logOmitted ? `&${OMITTED}` : ''}`;
}

/** The encoded recording in the current URL, or null. */
export function fragmentPayload(hash = window.location.hash) {
  return hash.startsWith(FRAGMENT) ? hash.slice(FRAGMENT.length).split('&')[0] : null;
}

/** True when the current link says its session log was left out. */
export function fragmentLogOmitted(hash = window.location.hash) {
  return hash.startsWith(FRAGMENT) && hash.slice(FRAGMENT.length).split('&').slice(1).includes(OMITTED);
}

/** A copy of a recording without its session log, consent records and workshop details. */
export function withoutSession(recording) {
  const { session, session_hash: sh, workshop, consent, consent_hash: ch, ...rest } = recording;
  return rest;
}

/** Decode the part after `#rec=` back into a recording object. Throws an Error with a sentence. */
export async function decodePayload(payload) {
  if (!linkSupported()) throw new Error('This browser cannot open share links (no DecompressionStream). Ask for the recording file instead.');
  let bytes;
  try {
    bytes = fromBase64url(payload.trim());
  } catch {
    throw new Error('The link is damaged: the part after #rec= is not base64url.');
  }
  let text;
  try {
    text = new TextDecoder().decode(await pipe(bytes, new DecompressionStream('deflate-raw')));
  } catch {
    throw new Error('The link is damaged or cut short: it does not decompress. Copy the whole link, or ask for the recording file.');
  }
  try {
    return JSON.parse(text);
  } catch {
    throw new Error('The link decompresses, but what it holds is not JSON.');
  }
}

/** Remove the fragment from the address bar without reloading or adding a history entry. */
export function clearFragment() {
  if (window.location.hash) window.history.replaceState(null, '', `${window.location.pathname}${window.location.search}`);
}
