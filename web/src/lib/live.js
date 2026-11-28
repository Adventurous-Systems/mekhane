// The live stream: one WebSocket at /api/live per run (docs/BUILD_PLAN.md section 9). The socket
// holds the compiled diagram and the state, so Play no longer resends the diagram each step.

import { apiLocked } from './api';

/** ws: or wss: to match the page, on the page's own host, so the Vite proxy can forward it. */
export function liveUrl() {
  const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  return `${proto}//${window.location.host}/api/live`;
}

/**
 * Open the socket. Resolves with it once it is open; rejects if it errors, closes or takes longer
 * than `timeoutMs`, so the caller can fall back to the REST endpoints.
 */
export function openLive(timeoutMs = 3000) {
  return new Promise((resolve, reject) => {
    if (apiLocked() || typeof WebSocket === 'undefined') { reject(new Error('The live stream is not available.')); return; }
    let sock;
    try {
      sock = new WebSocket(liveUrl());
    } catch (e) {
      reject(e);
      return;
    }
    let settled = false;
    const done = (ok, value) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      sock.onopen = null;
      sock.onerror = null;
      sock.onclose = null;
      if (ok) resolve(sock);
      else { try { sock.close(); } catch { /* already closed */ } reject(value); }
    };
    const timer = setTimeout(() => done(false, new Error('The live stream did not open in time.')), timeoutMs);
    sock.onopen = () => done(true, sock);
    sock.onerror = () => done(false, new Error('The live stream could not be opened.'));
    sock.onclose = () => done(false, new Error('The live stream closed while opening.'));
  });
}
