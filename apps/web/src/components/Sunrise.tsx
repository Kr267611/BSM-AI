/**
 * The home screen's backdrop: layer after layer of mountain ridges fading into morning mist, with a bright sun.
 * On load the night lifts, the stars fade and the sun climbs out from behind the far ridges; afterwards only the
 * mist drifts and the sun's rays turn slowly.
 * Every element's own style is the finished morning; the CSS animations only play the way there
 * (globals.css, `bsm-sun-*`), so "reduce motion" simply turns them off and shows the end.
 */

function seeded(seed: number) {
  let s = seed;
  return () => ((s = (s * 16807) % 2147483647) - 1) / 2147483646;
}

/** A jagged-but-soft ridge line across the whole width (Catmull-Rom through random heights), closed to the bottom. */
function ridge(seed: number, base: number, amp: number): string {
  const rand = seeded(seed);
  const pts: [number, number][] = [];
  for (let x = -200; x <= 1800; x += 64) {
    const lift = rand() ** 1.2 * amp * (rand() < 0.2 ? 1.7 : 1);
    pts.push([x, base - lift]);
  }
  let d = `M${pts[0][0]} ${pts[0][1].toFixed(1)}`;
  for (let i = 0; i < pts.length - 1; i++) {
    const p0 = pts[Math.max(i - 1, 0)], p1 = pts[i], p2 = pts[i + 1], p3 = pts[Math.min(i + 2, pts.length - 1)];
    const c1 = [p1[0] + (p2[0] - p0[0]) / 12, p1[1] + (p2[1] - p0[1]) / 12];
    const c2 = [p2[0] - (p3[0] - p1[0]) / 12, p2[1] - (p3[1] - p1[1]) / 12];
    d += ` C${c1[0].toFixed(1)} ${c1[1].toFixed(1)} ${c2[0].toFixed(1)} ${c2[1].toFixed(1)} ${p2[0]} ${p2[1].toFixed(1)}`;
  }
  return `${d} V1000 H-200 Z`;
}

const HAZE = "#dfe9f1";
// Far to near: paler and lower-contrast in the distance, deep blue-green up front.
const LAYERS = [
  { base: 640, amp: 45, color: "#bcd0e2", seed: 11 },
  { base: 680, amp: 65, color: "#9db8d1", seed: 23 },
  { base: 726, amp: 75, color: "#7f9fbf", seed: 37 },
  { base: 778, amp: 85, color: "#61839f", seed: 41 },
  { base: 836, amp: 90, color: "#456682", seed: 59 },
  { base: 896, amp: 95, color: "#2a4a60", seed: 67 },
  { base: 958, amp: 85, color: "#132d36", seed: 83 },
].map((l) => ({ ...l, d: ridge(l.seed, l.base, l.amp) }));

const STARS = (() => {
  const rand = seeded(7);
  return Array.from({ length: 60 }, () => ({
    x: Math.round(rand() * 1600),
    y: Math.round(rand() * 520),
    r: +(0.6 + rand() * 1.2).toFixed(2),
  }));
})();

const RAYS = Array.from({ length: 14 }, (_, i) => (i * 360) / 14);

export function Sunrise() {
  return (
    <div aria-hidden className="pointer-events-none absolute inset-0 -z-10 overflow-hidden">
      <svg viewBox="0 0 1600 1000" preserveAspectRatio="xMidYMax slice" className="h-full w-full">
        <defs>
          <linearGradient id="bsm-sun-sky" x1="0" y1="0" x2="0" y2="700" gradientUnits="userSpaceOnUse">
            <stop offset="0" stopColor="#24548c" />
            <stop offset="0.38" stopColor="#5687bd" />
            <stop offset="0.62" stopColor="#a4c4e2" />
            <stop offset="0.86" stopColor="#e4edf4" />
            <stop offset="1" stopColor="#f6f0e4" />
          </linearGradient>
          <radialGradient id="bsm-sun-glow">
            <stop offset="0" stopColor="#ffffff" stopOpacity="0.95" />
            <stop offset="0.12" stopColor="#fffbea" stopOpacity="0.75" />
            <stop offset="0.4" stopColor="#fff3d6" stopOpacity="0.22" />
            <stop offset="1" stopColor="#fff3d6" stopOpacity="0" />
          </radialGradient>
          <linearGradient id="bsm-sun-ray" x1="0" y1="0" x2="1" y2="0">
            <stop offset="0" stopColor="#ffffff" stopOpacity="0.5" />
            <stop offset="1" stopColor="#ffffff" stopOpacity="0" />
          </linearGradient>
          {LAYERS.map((l, i) => (
            <linearGradient key={i} id={`bsm-sun-ridge-${i}`} x1="0" y1={l.base - l.amp * 1.6} x2="0" y2={l.base + 70}
              gradientUnits="userSpaceOnUse">
              <stop offset="0" stopColor={l.color} />
              <stop offset="1" stopColor={HAZE} stopOpacity={i < 6 ? 0.9 : 0} />
            </linearGradient>
          ))}
          <filter id="bsm-sun-blur" x="-20%" y="-300%" width="140%" height="700%">
            <feGaussianBlur stdDeviation="18" />
          </filter>
        </defs>

        <rect width="1600" height="1000" fill="url(#bsm-sun-sky)" />
        <g filter="url(#bsm-sun-blur)">
          <ellipse cx="560" cy="585" rx="620" ry="16" fill="#fbf3e2" opacity="0.7" />
          <ellipse cx="1180" cy="600" rx="560" ry="12" fill="#ffffff" opacity="0.6" />
        </g>

        {/* Drawn below the far ridges; its CSS transform is where it ends up (high in the middle on phones,
            up and to the right on wider screens, clear of the greeting). */}
        <g className="bsm-sun-rise">
          <circle cx="800" cy="720" r="300" fill="url(#bsm-sun-glow)" className="bsm-sun-pulse" />
          <g className="bsm-sun-rays" style={{ transformOrigin: "800px 720px" }}>
            {RAYS.map((a) => (
              <polygon key={a} points="800,716 1040,712 1040,728 800,724" fill="url(#bsm-sun-ray)"
                transform={`rotate(${a} 800 720)`} opacity="0.35" />
            ))}
          </g>
          <circle cx="800" cy="720" r="30" fill="#ffffff" />
        </g>

        {LAYERS.map((l, i) => (
          <g key={i}>
            <path d={l.d} fill={`url(#bsm-sun-ridge-${i})`} />
            {i > 0 && i < 6 && (
              <g className={`bsm-sun-mist ${i % 2 ? "bsm-sun-mist-slow" : ""}`} filter="url(#bsm-sun-blur)">
                <ellipse cx={i % 2 ? 520 : 1080} cy={l.base + 22} rx="640" ry="26" fill="#ffffff" opacity={0.5 - i * 0.06} />
              </g>
            )}
          </g>
        ))}

        <rect width="1600" height="1000" fill="#050a18" opacity="0" className="bsm-sun-night" />
        <g className="bsm-sun-stars" opacity="0">
          {STARS.map((s, i) => (
            <circle key={i} cx={s.x} cy={s.y} r={s.r} fill="#e9eeff" />
          ))}
        </g>
      </svg>
    </div>
  );
}
