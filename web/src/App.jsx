import { useEffect } from 'react';
import TopBar from './components/TopBar';
import Palette from './components/Palette';
import Canvas from './components/canvas/Canvas';
import Inspector from './components/Inspector';
import RunBar from './components/RunBar';
import Results from './components/Results';
import ReplayBar from './components/replay/ReplayBar';
import ReplayPanel from './components/replay/ReplayPanel';
import ReplayBanner from './components/replay/ReplayBanner';
import { ConsentDialog, WorkshopDialog } from './components/session/SessionDialogs';
import useServiceStore from './stores/serviceStore';
import useDiagramStore from './stores/diagramStore';
import useReplayStore, { replayActive } from './stores/replayStore';
import { fragmentPayload } from './lib/share';

function ServiceBanner() {
  const status = useServiceStore((s) => s.status);
  const check = useServiceStore((s) => s.check);
  if (status !== 'down') return null;
  return (
    <div className="banner banner--error" role="alert" data-testid="service-banner">
      <div>
        <strong>The simulation service is not reachable.</strong>{' '}
        You can still edit, import and export, and replay recordings. Examples, checking and runs need the service: start it with{' '}
        <code>uv run mekhane-service</code> (port 8000).
      </div>
      <button type="button" className="btn btn--small" onClick={() => check()}>Try again</button>
    </div>
  );
}

function NoticeBanner() {
  const notice = useDiagramStore((s) => s.notice);
  const setNotice = useDiagramStore((s) => s.setNotice);
  if (!notice) return null;
  return (
    <div className={`banner banner--${notice.level === 'error' ? 'error' : 'info'}`} role="status" data-testid="notice">
      <div>
        <strong>{notice.title}</strong>
        {notice.lines?.length > 0 && <ul className="banner__lines">{notice.lines.map((l) => <li key={l}>{l}</li>)}</ul>}
      </div>
      <button type="button" className="btn btn--small" onClick={() => setNotice(null)}>Dismiss</button>
    </div>
  );
}

const confirmDiscard = () => !useDiagramStore.getState().dirty
  || window.confirm('Open the shared recording? The unsaved changes to the current diagram will be lost. Export first to keep them.');

export default function App() {
  const status = useServiceStore((s) => s.status);
  const check = useServiceStore((s) => s.check);
  const replay = useReplayStore(replayActive);
  const opening = useReplayStore((s) => s.status === 'opening');

  // A share link opens replay mode; the service is not contacted at all.
  useEffect(() => {
    if (fragmentPayload() !== null) useReplayStore.getState().openFromFragment();
    const onHash = () => {
      if (fragmentPayload() === null) return;
      if (useReplayStore.getState().status === 'off' && !confirmDiscard()) return;
      useReplayStore.getState().openFromFragment();
    };
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, []);

  useEffect(() => { if (!replay) check(); }, [replay, check]);
  // While the service is down, look again every ten seconds so the banner clears by itself.
  useEffect(() => {
    if (replay || status !== 'down') return undefined;
    const t = setInterval(() => check(), 10000);
    return () => clearInterval(t);
  }, [replay, status, check]);

  return (
    <div className={`app ${replay ? 'app--replay' : ''}`}>
      <TopBar />
      {replay ? <ReplayBanner /> : <ServiceBanner />}
      <NoticeBanner />
      {opening ? (
        <div className="app__opening" data-testid="replay-opening">Opening the shared recording&hellip;</div>
      ) : (
        <>
          <div className={`app__body ${replay ? 'app__body--replay' : ''}`}>
            {!replay && <Palette />}
            <main className="app__centre">
              <Canvas />
              {replay ? <ReplayBar /> : <RunBar />}
            </main>
            {replay ? <ReplayPanel /> : <Inspector />}
          </div>
          <Results />
        </>
      )}
      {!replay && <WorkshopDialog />}
      {!replay && <ConsentDialog />}
    </div>
  );
}
