import useReplayStore from '../../stores/replayStore';
import useServiceStore from '../../stores/serviceStore';

const HASH_TEXT = {
  pending: 'checking it against the trace…',
  match: 'matches the trace in this recording',
  mismatch: 'does not match the trace in this recording: the trace has been altered',
  unavailable: 'not checked here (this browser offers no SHA-256 on this address)',
};

/** Says plainly that this is a replay, with the trace hash, and offers Verify and Edit a copy. */
export default function ReplayBanner() {
  const title = useReplayStore((s) => s.title);
  const recording = useReplayStore((s) => s.recording);
  const hash = useReplayStore((s) => s.hash);
  const verify = useReplayStore((s) => s.verification);
  const logOmitted = useReplayStore((s) => s.logOmitted);
  const service = useServiceStore((s) => s.status);
  const actions = useReplayStore.getState();
  if (!recording) return null;
  const down = service === 'down';
  return (
    <div className="banner banner--replay" role="status" data-testid="replay-banner">
      <div>
        <strong>Replay</strong> of <q>{title}</q>: a recorded run, shown read-only. Nothing is sent to the service unless you press Verify.
        <div className="banner__sub">
          Trace hash <code data-testid="replay-trace-hash">{recording.trace_hash}</code>{' '}
          <span className={hash.status === 'mismatch' ? 'banner__bad' : ''} data-testid="replay-hash-check" data-status={hash.status}>
            {HASH_TEXT[hash.status]}
          </span>
        </div>
        {logOmitted && (
          <div className="banner__sub" data-testid="replay-log-omitted">
            The session log was left out of this link because not every role agreed to sharing. The model run is complete.
          </div>
        )}
      </div>
      <div className="banner__actions">
        <button type="button" className="btn btn--small" onClick={actions.verify} disabled={down || verify.status === 'busy'} data-testid="verify"
                title={down ? 'The service is not reachable, so the recording cannot be re-run.' : 'Re-run the recording through the service and compare the trace'}>
          {verify.status === 'busy' ? 'Verifying…' : 'Verify'}
        </button>
        <button type="button" className="btn btn--small btn--primary" onClick={actions.editCopy} data-testid="edit-copy"
                title="Leave replay mode with this project in the editor">Edit a copy</button>
      </div>
    </div>
  );
}
