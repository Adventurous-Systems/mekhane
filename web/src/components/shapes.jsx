// The conventional Machinations shapes, drawn in a 56 by 56 box. `interactive` adds the inner outline
// that marks an interactive node; `random` puts a percent sign in a random gate.

export const SHAPE_SIZE = 56;

export function ShapeBody({ kind, interactive = false, random = false }) {
  switch (kind) {
    case 'pool':
      return (
        <>
          <circle className="mk-shape" cx="28" cy="28" r="24" />
          {interactive && <circle className="mk-shape mk-shape--inner" cx="28" cy="28" r="19.5" />}
        </>
      );
    case 'source':
      return (
        <>
          <polygon className="mk-shape" points="28,4 52,48 4,48" />
          {interactive && <polygon className="mk-shape mk-shape--inner" points="28,13 44.5,43.5 11.5,43.5" />}
        </>
      );
    case 'drain':
      return (
        <>
          <polygon className="mk-shape" points="4,8 52,8 28,52" />
          {interactive && <polygon className="mk-shape mk-shape--inner" points="11.5,12.5 44.5,12.5 28,43" />}
        </>
      );
    case 'converter':
      return (
        <>
          <polygon className="mk-shape" points="7,6 7,50 45,28" />
          <line className="mk-shape mk-shape--bar" x1="50" y1="6" x2="50" y2="50" />
          {interactive && <polygon className="mk-shape mk-shape--inner" points="11.5,14 11.5,42 36,28" />}
        </>
      );
    case 'gate':
      return (
        <>
          <polygon className="mk-shape" points="28,3 53,28 28,53 3,28" />
          {interactive && <polygon className="mk-shape mk-shape--inner" points="28,9.5 46.5,28 28,46.5 9.5,28" />}
          {random && <text className="mk-shape__glyph" x="28" y="32.5" textAnchor="middle">%</text>}
        </>
      );
    case 'delay':
      return (
        <>
          <circle className="mk-shape" cx="28" cy="28" r="23" />
          <line className="mk-shape mk-shape--hand" x1="28" y1="28" x2="28" y2="13" />
          <line className="mk-shape mk-shape--hand" x1="28" y1="28" x2="38" y2="33" />
          <circle className="mk-shape--pivot" cx="28" cy="28" r="2" />
        </>
      );
    case 'trader':
      return (
        <>
          <circle className="mk-shape mk-shape--soft" cx="28" cy="28" r="24" />
          {interactive && <circle className="mk-shape mk-shape--inner" cx="28" cy="28" r="19.5" />}
          <path className="mk-shape mk-shape--hand" d="M12 22 H40" />
          <polygon className="mk-shape--arrow" points="45,22 38,17.5 38,26.5" />
          <path className="mk-shape mk-shape--hand" d="M44 34 H16" />
          <polygon className="mk-shape--arrow" points="11,34 18,29.5 18,38.5" />
        </>
      );
    case 'register':
      return (
        <>
          <rect className="mk-shape" x="5" y="5" width="46" height="46" rx="3" />
          {interactive && <rect className="mk-shape mk-shape--inner" x="9.5" y="9.5" width="37" height="37" rx="2" />}
        </>
      );
    case 'end':
      return <rect className="mk-shape mk-shape--solid" x="9" y="9" width="38" height="38" rx="2" />;
    case 'assertion':
      return (
        <>
          <rect className="mk-shape" x="7" y="7" width="42" height="42" rx="3" />
          <text className="mk-shape__glyph mk-shape__glyph--bang" x="28" y="37" textAnchor="middle">!</text>
        </>
      );
    default:
      return null;
  }
}

export function ShapeIcon({ kind, size = 28 }) {
  return (
    <svg className="mk-icon" width={size} height={size} viewBox="0 0 56 56" aria-hidden="true">
      <ShapeBody kind={kind} />
    </svg>
  );
}
