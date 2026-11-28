// Video export (docs/BUILD_PLAN.md section 9): each replayed step is rasterised from the page with
// html-to-image, drawn with a title line and a step counter onto an offscreen canvas, and captured
// with MediaRecorder on canvas.captureStream() as WebM. Nothing is sent anywhere.
//
// Rasterising a step takes longer than a frame, so the recorder is paused while a step renders and
// resumed while it is shown: every step then holds for the same time in the video, whatever the
// machine's speed.

import { toCanvas } from 'html-to-image';

export const WIDTH = 1280;
export const HEIGHT = 720;
const TITLE_H = 56;
const FOOT_H = 28;
const CHART_H = 236;
const PAD = 20;
const INK = '#1d2733';
const INK_2 = '#5b6776';
const LINE = '#dde2e8';

export class Cancelled extends Error {
  constructor() { super('The video export was cancelled.'); }
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const nextPaint = () => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));

export function pickMimeType() {
  if (typeof MediaRecorder === 'undefined') return null;
  for (const t of ['video/webm;codecs=vp9', 'video/webm;codecs=vp8', 'video/webm']) {
    if (MediaRecorder.isTypeSupported(t)) return t;
  }
  return null;
}

export const videoSupported = () => typeof HTMLCanvasElement !== 'undefined'
  && typeof HTMLCanvasElement.prototype.captureStream === 'function' && pickMimeType() !== null;

/** Leave the canvas controls and toolbars out of the picture. */
function keep(node) {
  const c = node.classList;
  if (!c) return true;
  return !(c.contains('react-flow__controls') || c.contains('react-flow__panel') || c.contains('react-flow__minimap')
    || c.contains('react-flow__attribution') || c.contains('video-skip'));
}

// html-to-image does not carry SVG paint that comes from CSS classes into its copy, so shapes fall
// back to SVG defaults (solid black fill, no stroke) and edges vanish. While a frame is captured, each
// SVG element's computed paint is copied onto it as presentation attributes, then the attributes it
// had are put back. CSS outranks presentation attributes, so the page itself looks the same throughout.
const PAINT = ['fill', 'fill-opacity', 'stroke', 'stroke-width', 'stroke-dasharray', 'stroke-linecap',
  'stroke-linejoin', 'stroke-opacity', 'opacity', 'font-family', 'font-size', 'font-weight'];
const SVG_SHAPES = 'circle, ellipse, line, path, polygon, polyline, rect, text, tspan';

function pinSvgPaint(el) {
  const restore = [];
  for (const node of el.querySelectorAll(SVG_SHAPES)) {
    if (!(node instanceof SVGElement)) continue;
    const style = getComputedStyle(node);
    for (const name of PAINT) {
      const value = style.getPropertyValue(name);
      if (!value) continue;
      restore.push([node, name, node.getAttribute(name)]);
      node.setAttribute(name, value);
    }
  }
  return () => {
    for (let i = restore.length - 1; i >= 0; i -= 1) {
      const [node, name, before] = restore[i];
      if (before === null) node.removeAttribute(name);
      else node.setAttribute(name, before);
    }
  };
}

async function raster(el, backgroundColor) {
  if (!el) return null;
  const unpin = pinSvgPaint(el);
  try {
    return await toCanvas(el, { pixelRatio: 1, backgroundColor, skipFonts: true, filter: keep });
  } finally {
    unpin();
  }
}

function fit(ctx, img, x, y, w, h) {
  if (!img || !img.width || !img.height) return;
  const s = Math.min(w / img.width, h / img.height);
  const dw = img.width * s;
  const dh = img.height * s;
  ctx.drawImage(img, x + (w - dw) / 2, y + (h - dh) / 2, dw, dh);
}

function clip(ctx, text, width) {
  if (ctx.measureText(text).width <= width) return text;
  let t = text;
  while (t.length > 1 && ctx.measureText(`${t}…`).width > width) t = t.slice(0, -1);
  return `${t}…`;
}

function compose(ctx, { diagram, chart, title, counter, foot }) {
  ctx.fillStyle = '#ffffff';
  ctx.fillRect(0, 0, WIDTH, HEIGHT);
  ctx.textBaseline = 'middle';

  ctx.font = '600 22px system-ui, -apple-system, "Segoe UI", sans-serif';
  const counterWidth = ctx.measureText(counter).width;
  ctx.fillStyle = INK;
  ctx.textAlign = 'right';
  ctx.fillText(counter, WIDTH - PAD, TITLE_H / 2);
  ctx.textAlign = 'left';
  ctx.fillText(clip(ctx, title, WIDTH - 3 * PAD - counterWidth), PAD, TITLE_H / 2);
  ctx.fillStyle = LINE;
  ctx.fillRect(0, TITLE_H - 1, WIDTH, 1);

  const diagramH = HEIGHT - TITLE_H - CHART_H - FOOT_H;
  ctx.fillStyle = '#fbfbfc';
  ctx.fillRect(0, TITLE_H, WIDTH, diagramH);
  fit(ctx, diagram, 0, TITLE_H, WIDTH, diagramH);
  ctx.fillStyle = LINE;
  ctx.fillRect(0, TITLE_H + diagramH, WIDTH, 1);
  fit(ctx, chart, PAD, TITLE_H + diagramH + 6, WIDTH - 2 * PAD, CHART_H - 10);

  ctx.font = '13px ui-monospace, Menlo, Consolas, monospace';
  ctx.fillStyle = INK_2;
  ctx.fillText(clip(ctx, foot, WIDTH - 2 * PAD), PAD, HEIGHT - FOOT_H / 2);
}

/**
 * Record `count` steps as WebM. `show(i)` puts step i on the page; `elements()` returns the diagram
 * and chart elements to rasterise; `describe(i)` is the step counter text. Resolves with the Blob.
 */
export async function recordWebm({ count, show, elements, describe, title, foot, stepsPerSecond = 2, onProgress = () => {}, cancelled = () => false }) {
  const mimeType = pickMimeType();
  if (!mimeType || !videoSupported()) throw new Error('This browser cannot record WebM video from a canvas.');
  const out = document.createElement('canvas');
  out.width = WIDTH;
  out.height = HEIGHT;
  const ctx = out.getContext('2d');
  const frame = document.createElement('canvas');
  frame.width = WIDTH;
  frame.height = HEIGHT;
  const fctx = frame.getContext('2d');

  const stream = out.captureStream(0);
  const [track] = stream.getVideoTracks();
  const recorder = new MediaRecorder(stream, { mimeType, videoBitsPerSecond: 3_000_000 });
  const chunks = [];
  recorder.ondataavailable = (e) => { if (e.data && e.data.size) chunks.push(e.data); };
  const stopped = new Promise((resolve, reject) => {
    recorder.onstop = resolve;
    recorder.onerror = (e) => reject(e.error || new Error('The browser stopped recording.'));
  });

  const hold = 1000 / stepsPerSecond;
  const tick = Math.min(100, hold);
  const paint = () => {
    ctx.drawImage(frame, 0, 0);
    if (typeof track.requestFrame === 'function') track.requestFrame();
  };

  try {
    for (let i = 0; i < count; i += 1) {
      if (cancelled()) throw new Cancelled();
      onProgress(i, count);
      await show(i);
      await nextPaint();
      const { diagram, chart } = elements();
      const [d, c] = await Promise.all([raster(diagram, '#fbfbfc'), raster(chart, '#ffffff')]);
      compose(fctx, { diagram: d, chart: c, title, counter: describe(i), foot });
      if (i === 0) recorder.start();
      else recorder.resume();
      for (let t = 0; t < hold; t += tick) {
        paint();
        await sleep(tick);
      }
      recorder.pause();
    }
    // Hold the last step a little longer so players do not cut it short.
    recorder.resume();
    for (let t = 0; t < hold / 2; t += tick) { paint(); await sleep(tick); }
    recorder.stop();
    await stopped;
  } catch (e) {
    if (recorder.state !== 'inactive') recorder.stop();
    throw e;
  } finally {
    track.stop();
  }
  return new Blob(chunks, { type: 'video/webm' });
}
