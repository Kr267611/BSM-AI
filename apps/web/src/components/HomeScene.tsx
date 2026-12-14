/**
 * The chat backdrop: a cargo ship seen from above, carrying Bhaskar Silk Mills containers across a dark sea, drawn as
 * a holographic overlay. On load the ship sails in; afterwards the sea keeps flowing past, the wake trails, the ship
 * rocks gently and a scan line sweeps the deck.
 * Every element's own style is the finished scene; the CSS animations (globals.css, `bsm-ship-*`) only play the way
 * there, so "reduce motion" simply turns them off. In a conversation a dark veil sits on top so answers stay readable.
 */

const NAME = "BHASKAR SILK MILLS PVT LTD";
const CYAN = "#53d8ff";
const COS = Math.cos((25 * Math.PI) / 180);
const SIN = Math.sin((25 * Math.PI) / 180);
/** "Straight up on screen" in the ship's own (rotated) frame, used to raise container tops and drop the hull side. */
const UP = { x: SIN, y: -COS };

function seeded(seed: number) {
  let s = seed;
  return () => ((s = (s * 16807) % 2147483647) - 1) / 2147483646;
}

// Small ripples on the sea, one 1400-wide tile (drawn three times side by side so it can scroll without a seam).
const RIPPLES = (() => {
  const rand = seeded(19);
  return Array.from({ length: 150 }, () => {
    const x = Math.round(rand() * 1400);
    const y = Math.round(-900 + rand() * 1800);
    const w = Math.round(18 + rand() * 46);
    return { d: `M${x} ${y} q${w / 2} ${-(2 + rand() * 3).toFixed(1)} ${w} 0`, o: +(0.05 + rand() * 0.12).toFixed(2) };
  });
})();

const HULL =
  "M-540 -120 L380 -120 C470 -120 540 -62 578 0 C540 62 470 120 380 120 L-540 120 Q-566 120 -566 94 L-566 -94 Q-566 -120 -540 -120 Z";
const DECK =
  "M-526 -104 L374 -104 C452 -104 512 -56 548 0 C512 56 452 104 374 104 L-526 104 Q-548 104 -548 84 L-548 -84 Q-548 -104 -526 -104 Z";

// Near side of the hull (the +y edge, dropped down the screen), where the company name is painted.
const SIDE_DROP = 46;
const sx = -UP.x * SIDE_DROP;
const sy = -UP.y * SIDE_DROP;
const HULL_SIDE = `M-566 94 Q-566 120 -540 120 L380 120 C470 120 540 62 578 0 L${578 + sx} ${sy} C${540 + sx} ${62 + sy} ${470 + sx} ${120 + sy} ${380 + sx} ${120 + sy} L${-540 + sx} ${120 + sy} Q${-566 + sx} ${120 + sy} ${-566 + sx} ${94 + sy} Z`;

type Box = { x: number; w: number; h: number; hot?: boolean };
// Container bays along the deck, front of the bridge to the bow; h = stack height.
const BAYS: Box[] = [
  { x: -372, w: 84, h: 26 },
  { x: -280, w: 84, h: 38 },
  { x: -188, w: 84, h: 30 },
  { x: -96, w: 84, h: 38 },
  { x: -4, w: 84, h: 38, hot: true },
  { x: 88, w: 84, h: 30 },
  { x: 180, w: 84, h: 38 },
  { x: 272, w: 78, h: 24 },
];

/** A box on the deck: footprint, the two sides that face the viewer, then the lid raised by `h`. */
function Block({ x, w, y0, y1, h, top, side, stroke, children }: {
  x: number; w: number; y0: number; y1: number; h: number;
  top: string; side: string; stroke: string; children?: React.ReactNode;
}) {
  const ox = UP.x * h, oy = UP.y * h;
  const tx = (px: number, py: number) => `${(px + ox).toFixed(1)},${(py + oy).toFixed(1)}`;
  const leftSide = `${x},${y0} ${x},${y1} ${tx(x, y1)} ${tx(x, y0)}`;
  const nearSide = `${x},${y1} ${x + w},${y1} ${tx(x + w, y1)} ${tx(x, y1)}`;
  return (
    <g>
      <polygon points={leftSide} fill={side} stroke={stroke} strokeOpacity="0.5" strokeWidth="1" />
      <polygon points={nearSide} fill={side} stroke={stroke} strokeOpacity="0.5" strokeWidth="1" />
      <g transform={`translate(${ox.toFixed(1)} ${oy.toFixed(1)})`}>
        <rect x={x} y={y0} width={w} height={y1 - y0} fill={top} stroke={stroke} strokeWidth="1.4" />
        {children}
      </g>
    </g>
  );
}

function Containers() {
  return (
    <>
      {BAYS.map((b, i) => {
        const hot = !!b.hot;
        const stroke = hot ? "#ffb26b" : CYAN;
        return (
          <Block key={i} x={b.x} w={b.w} y0={-98} y1={98} h={b.h}
            top={hot ? "url(#bsm-ship-hot)" : "url(#bsm-ship-box)"} side={hot ? "#7a3a12" : "#0f3b4c"} stroke={stroke}>
            {/* 5 containers across the beam, with corrugation lines along each. */}
            {[-58.8, -19.6, 19.6, 58.8].map((y) => (
              <line key={y} x1={b.x} x2={b.x + b.w} y1={y} y2={y} stroke={stroke} strokeOpacity="0.7" strokeWidth="1" />
            ))}
            {Array.from({ length: Math.floor(b.w / 7) }, (_, k) => (
              <line key={k} x1={b.x + 7 + k * 7} x2={b.x + 7 + k * 7} y1={-98} y2={98} stroke={stroke} strokeOpacity="0.16" strokeWidth="1" />
            ))}
            <text x={b.x + b.w / 2} y={0} transform={`rotate(-90 ${b.x + b.w / 2} 0)`} textAnchor="middle" dominantBaseline="middle"
              fontSize={hot ? 13 : 11} fontWeight={hot ? 700 : 600} letterSpacing="1.5" fill={hot ? "#fff3e2" : CYAN} fillOpacity={hot ? 1 : 0.55}>
              BHASKAR SILK MILLS
            </text>
          </Block>
        );
      })}
    </>
  );
}

function Bridge() {
  return (
    <>
      <Block x={-534} w={112} y0={-96} y1={96} h={58} top="url(#bsm-ship-bridge)" side="#5d7480" stroke="#bfeeff">
        {[-60, -20, 20, 60].map((y) => (
          <line key={y} x1={-534} x2={-422} y1={y} y2={y} stroke="#bfeeff" strokeOpacity="0.35" strokeWidth="1" />
        ))}
      </Block>
      <Block x={-508} w={62} y0={-64} y1={64} h={92} top="#dbe9ef" side="#6f8794" stroke="#e8fbff">
        {/* Bridge windows along the front edge. */}
        {Array.from({ length: 9 }, (_, k) => (
          <rect key={k} x={-452} y={-56 + k * 13} width={4} height={8} fill="#0b2531" />
        ))}
      </Block>
      {/* Funnel and mast. */}
      <circle cx={-530 + UP.x * 104} cy={UP.y * 104} r={10} fill="#1c2b33" stroke="#bfeeff" strokeWidth="1.2" />
      <line x1={-412} y1={0} x2={-412 + UP.x * 120} y2={UP.y * 120} stroke="#cfeeff" strokeWidth="2" />
    </>
  );
}

export function HomeScene({ dim = false }: { dim?: boolean }) {
  const hotX = 38 + UP.x * 38, hotY = UP.y * 38;
  return (
    <div aria-hidden className="pointer-events-none absolute inset-0 -z-10 overflow-hidden">
      <svg viewBox="0 0 1600 1000" preserveAspectRatio="xMidYMax slice" className="h-full w-full">
        <defs>
          <radialGradient id="bsm-ship-sea" cx="0.55" cy="0.45" r="0.8">
            <stop offset="0" stopColor="#10323d" />
            <stop offset="0.55" stopColor="#0a1f28" />
            <stop offset="1" stopColor="#050d12" />
          </radialGradient>
          <linearGradient id="bsm-ship-box" x1="0" y1="-98" x2="0" y2="98" gradientUnits="userSpaceOnUse">
            <stop offset="0" stopColor="#53d8ff" stopOpacity="0.34" />
            <stop offset="1" stopColor="#1a8fb8" stopOpacity="0.22" />
          </linearGradient>
          <linearGradient id="bsm-ship-hot" x1="0" y1="-98" x2="0" y2="98" gradientUnits="userSpaceOnUse">
            <stop offset="0" stopColor="#ffc27a" />
            <stop offset="1" stopColor="#e8722e" />
          </linearGradient>
          <linearGradient id="bsm-ship-bridge" x1="0" y1="-96" x2="0" y2="96" gradientUnits="userSpaceOnUse">
            <stop offset="0" stopColor="#c7dde6" />
            <stop offset="1" stopColor="#8fa9b5" />
          </linearGradient>
          <linearGradient id="bsm-ship-scanline" x1="0" y1="0" x2="1" y2="0">
            <stop offset="0" stopColor={CYAN} stopOpacity="0" />
            <stop offset="0.8" stopColor={CYAN} stopOpacity="0.35" />
            <stop offset="1" stopColor="#e6fbff" stopOpacity="0.8" />
          </linearGradient>
          <clipPath id="bsm-ship-clip">
            <path d={HULL} />
          </clipPath>
          <filter id="bsm-ship-soft" x="-50%" y="-50%" width="200%" height="200%">
            <feGaussianBlur stdDeviation="10" />
          </filter>
          <filter id="bsm-ship-glow" x="-30%" y="-30%" width="160%" height="160%">
            <feGaussianBlur stdDeviation="9" result="b" />
            <feMerge>
              <feMergeNode in="b" />
              <feMergeNode in="SourceGraphic" />
            </feMerge>
          </filter>
          <radialGradient id="bsm-ship-vignette" cx="0.5" cy="0.5" r="0.75">
            <stop offset="0.55" stopColor="#000" stopOpacity="0" />
            <stop offset="1" stopColor="#000" stopOpacity="0.6" />
          </radialGradient>
        </defs>

        <rect width="1600" height="1000" fill="url(#bsm-ship-sea)" />

        {/* Sea surface: ripples flow toward the stern, so the ship looks under way. */}
        <g transform="translate(910 705) rotate(-25)">
          <g className="bsm-ship-flow">
            {[-1400, 0, 1400].map((dx) => (
              <g key={dx} transform={`translate(${dx} 0)`}>
                {RIPPLES.map((r, i) => (
                  <path key={i} d={r.d} fill="none" stroke="#8fd3e2" strokeOpacity={r.o} strokeWidth="1.3" strokeLinecap="round" />
                ))}
              </g>
            ))}
          </g>
        </g>

        <g className="bsm-ship-sail">
          {/* Low and a little right of centre, so the greeting and the input box sit on open water. */}
          <g transform="translate(910 705) rotate(-25) scale(0.74)">
            {/* Wake behind the stern and the bow wave. */}
            <g opacity="0.55">
              <ellipse cx="-640" cy="0" rx="120" ry="80" fill="#cfefff" opacity="0.18" filter="url(#bsm-ship-soft)" />
              <path className="bsm-ship-wake" d="M-560 -104 C-760 -150 -980 -250 -1300 -380" fill="none" stroke="#e6fbff" strokeWidth="3" />
              <path className="bsm-ship-wake" d="M-560 104 C-760 150 -980 250 -1300 380" fill="none" stroke="#e6fbff" strokeWidth="3" />
              <path className="bsm-ship-wake bsm-ship-wake-slow" d="M-570 -40 C-800 -60 -1050 -90 -1350 -120" fill="none" stroke="#e6fbff" strokeWidth="2" opacity="0.6" />
              <path className="bsm-ship-wake bsm-ship-wake-slow" d="M-570 40 C-800 60 -1050 90 -1350 120" fill="none" stroke="#e6fbff" strokeWidth="2" opacity="0.6" />
              <path d="M572 -8 C520 -90 430 -150 300 -190 M572 8 C520 90 430 150 300 190" fill="none" stroke="#e6fbff" strokeWidth="2.5" opacity="0.5" />
            </g>

            <g className="bsm-ship-bob">
              {/* Hull with its painted side, then the deck. */}
              <path d={HULL_SIDE} fill="#0c1b22" stroke={CYAN} strokeOpacity="0.6" strokeWidth="1.2" />
              <text x={-90 + sx / 2} y={124 + sy / 2} transform={`skewX(${(-Math.atan(UP.x / -UP.y) * 180) / Math.PI})`}
                textAnchor="middle" dominantBaseline="middle" fontSize="24" fontWeight="700" letterSpacing="5" fill="#e9fbff" fillOpacity="0.9"
                style={{ transformBox: "fill-box", transformOrigin: "center" }}>
                {NAME}
              </text>
              <path d={HULL} fill="#122630" stroke={CYAN} strokeWidth="2" filter="url(#bsm-ship-glow)" />
              <path d={DECK} fill="#0d1d25" stroke={CYAN} strokeOpacity="0.45" strokeWidth="1" />

              <Bridge />
              <Containers />

              {/* Scan line sweeping the deck. */}
              <g clipPath="url(#bsm-ship-clip)">
                <rect className="bsm-ship-scan" x={-700} y={-140} width={120} height={280} fill="url(#bsm-ship-scanline)" />
              </g>

              {/* Target marks around the highlighted container. */}
              <g className="bsm-ship-hud">
                <g stroke="#ffcf9a" strokeWidth="2.5" fill="none" className="bsm-ship-pulse">
                  <path d={`M${hotX - 60} ${hotY - 118} h-14 v14 M${hotX + 60} ${hotY - 118} h14 v14 M${hotX - 60} ${hotY + 118} h-14 v-14 M${hotX + 60} ${hotY + 118} h14 v-14`} />
                </g>
                <circle cx={hotX} cy={hotY} r={170} fill="none" stroke={CYAN} strokeOpacity="0.4" strokeWidth="1.5" strokeDasharray="6 12" className="bsm-ship-ring" />
              </g>
            </g>
          </g>
        </g>

        <rect width="1600" height="1000" fill="url(#bsm-ship-vignette)" />
      </svg>
      {/* Behind a conversation: darken the scene so light text on top stays readable, the ship still showing through. */}
      <div
        className={`absolute inset-0 bg-gradient-to-b from-[#05090f]/85 via-[#05090f]/75 to-[#05090f]/60 transition-opacity duration-700 ${dim ? "opacity-100" : "opacity-0"}`}
      />
    </div>
  );
}
