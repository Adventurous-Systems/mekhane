import { useRef, useState } from 'react';
import useReplayStore from '../../stores/replayStore';
import useRunStore from '../../stores/runStore';
import useServiceStore, { canConvert } from '../../stores/serviceStore';
import useDiagramStore from '../../stores/diagramStore';
import { isRecording } from '../../lib/recording';
import { videoSupported } from '../../lib/video';

const SPEEDS = [1, 2, 5, 10];
const FORMATS = [['webm', 'WebM'], ['mp4', 'MP4'], ['gif', 'GIF']];

function VideoControls() {
  const video = useReplayStore((s) => s.video);
  const speed = useReplayStore((s) => s.speed);
  const steps = useRunStore((s) => s.history.length);
  const convert = useServiceStore(canConvert);
  const [format, setFormat] = useState('webm');
  const actions = useReplayStore.getState();
  const supported = videoSupported();
  const busy = video.status === 'recording' || video.status === 'converting';
  const chosen = format !== 'webm' && !convert ? 'webm' : format;
  const seconds = Math.ceil(steps / speed);

  return (
    <div className="runbar__group" data-testid="video-controls">
      <select className="field__input runbar__speed" value={chosen} onChange={(e) => setFormat(e.target.value)} disabled={busy}
              aria-label="Video format" data-testid="video-format">
        {FORMATS.map(([v, label]) => (
          <option key={v} value={v} disabled={v !== 'webm' && !convert}>
            {label}{v !== 'webm' && !convert ? ' (needs the service with ffmpeg)' : ''}
          </option>
        ))}
      </select>
      <button type="button" className="btn" onClick={() => actions.exportVideo(chosen)} disabled={busy || !supported || !steps} data-testid="export-video"
              title={supported ? `Record every step at ${speed} step${speed === 1 ? '' : 's'} per second, about ${seconds} s` : 'This browser cannot record video from a canvas.'}>
        Export video
      </button>
      {video.status === 'recording' && (
        <span className="runbar__status" data-testid="video-status" data-status="recording">
          Recording step {video.done + 1} of {video.count}. Keep this tab in front.{' '}
          <button type="button" className="btn btn--small" onClick={actions.cancelVideo} data-testid="video-cancel">Cancel</button>
        </span>
      )}
      {video.status === 'converting' && <span className="runbar__status" data-testid="video-status" data-status="converting">Converting to {video.format.toUpperCase()} on the service…</span>}
      {video.status === 'done' && <span className="runbar__status" data-testid="video-status" data-status="done">Saved {video.name}</span>}
      {video.status === 'error' && <span className="runbar__status runbar__error" data-testid="video-status" data-status="error">{video.message}</span>}
    </div>
  );
}

/** Play, pause, step and scrub through a recording; export video; load a second one to compare. */
export default function ReplayBar() {
  const display = useRunStore((s) => s.display);
  const history = useRunStore((s) => s.history);
  const playing = useReplayStore((s) => s.playing);
  const speed = useReplayStore((s) => s.speed);
  const videoBusy = useVideoBusy();
  const actions = useReplayStore.getState();
  const fileRef = useRef(null);
  const setNotice = useDiagramStore((s) => s.setNotice);
  if (!display) return <div className="runbar" data-testid="replay-bar" />;
  const last = history.length - 1;
  const lastStep = history[last].step;

  const onCompareFile = async (e) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    try {
      const json = JSON.parse(await file.text());
      if (!isRecording(json)) throw new Error('It is not a mekhane recording.');
      actions.compareWith(json, file.name);
    } catch (err) {
      setNotice({ level: 'error', title: `Could not compare with ${file.name}`, lines: [err.message] });
    }
  };

  return (
    <div className="runbar" data-testid="replay-bar">
      <div className="runbar__group">
        <button type="button" className="btn" onClick={actions.first} disabled={videoBusy || display.index === 0} data-testid="replay-first" title="Go to the start">&#124;&#9664;</button>
        <button type="button" className="btn" onClick={() => actions.stepBy(-1)} disabled={videoBusy || display.index === 0} data-testid="replay-prev" title="One step back">&#9664;</button>
        {playing
          ? <button type="button" className="btn btn--on" onClick={actions.pause} data-testid="replay-pause">Pause</button>
          : <button type="button" className="btn btn--primary" onClick={actions.play} disabled={videoBusy || last < 1} data-testid="replay-play">Play</button>}
        <button type="button" className="btn" onClick={() => actions.stepBy(1)} disabled={videoBusy || display.index === last} data-testid="replay-next" title="One step forward">&#9654;</button>
        <button type="button" className="btn" onClick={actions.last} disabled={videoBusy || display.index === last} data-testid="replay-last" title="Go to the last step">&#9654;&#124;</button>
        <select className="field__input runbar__speed" value={speed} onChange={(e) => actions.setSpeed(Number(e.target.value))}
                aria-label="Replay and video speed" data-testid="replay-speed" disabled={videoBusy}>
          {SPEEDS.map((v) => <option key={v} value={v}>{v} step{v === 1 ? '' : 's'}/s</option>)}
        </select>
      </div>
      <div className="runbar__status" data-testid="replay-step" data-index={display.index} data-last={last} data-step={display.step}>
        {display.step < 0 ? 'Start' : `Step ${display.step} of ${lastStep}`}{display.index === last ? ' · end of the recording' : ''}
      </div>
      <VideoControls />
      <div className="runbar__group">
        <button type="button" className="btn" onClick={() => fileRef.current?.click()} disabled={videoBusy} data-testid="compare"
                title="Load a second recording and overlay its lines, dashed">Compare with&hellip;</button>
        <input ref={fileRef} type="file" accept=".json,application/json" hidden onChange={onCompareFile} data-testid="compare-file" />
      </div>
    </div>
  );
}

function useVideoBusy() {
  return useReplayStore((s) => s.video.status === 'recording' || s.video.status === 'converting');
}
