import { useEffect } from 'react';
import TopBar from './components/TopBar';
import Palette from './components/Palette';
import Canvas from './components/canvas/Canvas';
import Inspector from './components/Inspector';
import RunBar from './components/RunBar';
import Results from './components/Results';
import useServiceStore from './stores/serviceStore';
import useDiagramStore from './stores/diagramStore';

function ServiceBanner() {
  const status = useServiceStore((s) => s.status);
  const check = useServiceStore((s) => s.check);
  if (status !== 'down') return null;
  return (
    <div className="banner banner--error" role="alert" data-testid="service-banner">
      <div>
        <strong>The simulation service is not reachable.</strong>{' '}
        You can still edit, import and export. Examples, checking and runs need the service: start it with{' '}
        <code>uv run mekhane-service</code> (port 8000).
      </div>
      <button type="button" className="btn btn--small" onClick={check}>Try again</button>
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

export default function App() {
  const status = useServiceStore((s) => s.status);
  const check = useServiceStore((s) => s.check);

  useEffect(() => { check(); }, [check]);
  // While the service is down, look again every ten seconds so the banner clears by itself.
  useEffect(() => {
    if (status !== 'down') return undefined;
    const t = setInterval(check, 10000);
    return () => clearInterval(t);
  }, [status, check]);

  return (
    <div className="app">
      <TopBar />
      <ServiceBanner />
      <NoticeBanner />
      <div className="app__body">
        <Palette />
        <main className="app__centre">
          <Canvas />
          <RunBar />
        </main>
        <Inspector />
      </div>
      <Results />
    </div>
  );
}
