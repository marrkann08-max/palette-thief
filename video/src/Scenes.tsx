import React from "react";
import { AbsoluteFill, Img, interpolate, OffthreadVideo, Sequence, spring, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { BEAT, beats, bouncy, C, Card, Chapter, clamp, CutIn, display, ease, easeInOut, Label, mono, Reveal, serif, shake } from "./lib";
import data from "../public/data.json";
import app from "../public/app.json";
import timeline from "./timeline.json";

const palette = data.palette;

// One line of plain explanation, in the muted text colour, words rising one after another.
export const Explain: React.FC<{ text: string; delay?: number; width?: number; size?: number; align?: "left" | "center"; out?: number }> = ({ text, delay = 0, width = 820, size = 30, align = "left", out }) => (
  <Reveal words={text.split(" ")} delay={delay} size={size} weight={400} color={C.muted} tracking={-0.01} lineHeight={1.4} stagger={1} align={align} out={out}
    style={{ width, rowGap: 0 }} />
);

// 1. "Every picture has a palette."
export const Intro: React.FC = () => {
  const frame = useCurrentFrame();
  const out = beats(7);
  return (
    <AbsoluteFill style={{ justifyContent: "center", alignItems: "center" }}>
      <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 6 }}>
        <Reveal words={["Every", "picture"]} delay={beats(1)} size={170} weight={700} out={out} />
        <Reveal words={["has", "a", { text: "palette.", serif: true, color: C.accent }]} delay={beats(2.5)} size={170} weight={700} out={out} />
      </div>
      <div style={{ position: "absolute", bottom: 120, opacity: interpolate(frame, [beats(4), beats(5), out, out + 10], [0, 1, 1, 0], clamp) }}>
        <Reveal words={["This", "one", "is", "from", "1892."]} delay={beats(4)} size={34} weight={500} color={C.muted} tracking={-0.01} stagger={2} />
      </div>
    </AbsoluteFill>
  );
};

// 2. The painting, and its six colours popping out of it on the beat.
export const Painting: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const s = spring({ frame, fps, config: { damping: 200, stiffness: 90 } });
  const turn = interpolate(frame, [0, beats(4)], [-16, -6], { ...clamp, easing: easeInOut });
  return (
    <CutIn>
      <AbsoluteFill style={{ perspective: 2200 }}>
        <div style={{ position: "absolute", left: 170, top: 150, transform: `rotateY(${turn}deg) rotateX(4deg) translateZ(${(1 - s) * -300}px)`, transformStyle: "preserve-3d" }}>
          <Card src="painting.jpg" width={560} />
        </div>
        <div style={{ position: "absolute", left: 860, top: 210 }}>
          <Reveal words={["Six", "colours,", { text: "measured.", serif: true, color: C.accent }]} size={96} weight={700} align="left" stagger={3} style={{ width: 960 }} />
          <div style={{ display: "grid", gridTemplateColumns: "repeat(3, 280px)", gap: 24, marginTop: 56 }}>
            {palette.map((p, i) => {
              const b = bouncy(frame, fps, beats(1.5 + i * 0.5));
              return (
                <div key={i} style={{ display: "flex", alignItems: "center", gap: 18, opacity: Math.min(1, b * 2), transform: `scale(${0.6 + 0.4 * b})`, transformOrigin: "left center" }}>
                  <div style={{ width: 96, height: 96, borderRadius: 24, background: p.hex, boxShadow: `0 18px 50px ${p.hex}55, inset 0 0 0 1px rgba(255,255,255,0.12)` }} />
                  <div style={{ fontFamily: mono, color: C.text, fontSize: 26 }}>
                    {p.hex}
                    <div style={{ color: C.muted, fontSize: 21, marginTop: 4 }}>{Math.round(p.share * 100)}%</div>
                  </div>
                </div>
              );
            })}
          </div>
          <div style={{ marginTop: 56 }}>
            <Explain text="Paul Sérusier, Sous-bois au Huelgoat, 1892. Palette Thief finds the six colours it is made of, and how much of each." delay={beats(4.5)} width={880} />
          </div>
        </div>
      </AbsoluteFill>
    </CutIn>
  );
};

// 3. The drop: "Steal it."
export const Steal: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const hit = spring({ frame, fps, config: { damping: 16, stiffness: 220, mass: 0.8 } });
  const { x, y } = shake(frame, 22, 9);
  const flash = interpolate(frame, [0, 10], [0.55, 0], clamp);
  const second = spring({ frame: frame - beats(0.5), fps, config: { damping: 14, stiffness: 200 } });
  const tag = spring({ frame: frame - beats(2), fps, config: { damping: 200 } });
  return (
    <AbsoluteFill style={{ justifyContent: "center", alignItems: "center", transform: `translate(${x}px, ${y}px)` }}>
      <div style={{ display: "flex", alignItems: "baseline", gap: 44, transform: `scale(${1.4 - 0.4 * hit + 0.03 * (frame / beats(4))})` }}>
        <span style={{ fontFamily: display, fontWeight: 800, fontSize: 300, letterSpacing: "-0.06em", color: C.text }}>Steal</span>
        <span style={{ fontFamily: serif, fontStyle: "italic", fontSize: 330, color: C.accent, opacity: second, transform: `translateY(${(1 - second) * 60}px)`, display: "inline-block" }}>it.</span>
      </div>
      <div style={{ position: "absolute", bottom: 190, display: "flex", alignItems: "center", gap: 18, opacity: tag, transform: `translateY(${(1 - tag) * 20}px)` }}>
        <Img src={staticFile("logo.png")} style={{ width: 54, height: 54, borderRadius: 12 }} />
        <span style={{ fontFamily: display, fontWeight: 600, fontSize: 40, letterSpacing: "-0.02em", color: C.text }}>Palette Thief</span>
      </div>
      <AbsoluteFill style={{ background: "#ffffff", opacity: flash }} />
    </AbsoluteFill>
  );
};

// 4. A montage: six photos, each repainted in the painting's colours on the beat.
export const Montage: React.FC = () => {
  const frame = useCurrentFrame();
  const per = beats(3);
  const i = Math.min(5, Math.floor(frame / per));
  const local = frame - i * per;
  const wipe = interpolate(local, [beats(0.6), beats(0.6) + 30], [0, 100], { ...clamp, easing: easeInOut });
  const zoom = 1.12 - 0.08 * (local / per);
  const dir = i % 2 ? 1 : -1;
  const pan = dir * 30 * (local / per);
  const enter = interpolate(local, [0, 10], [0, 1], { ...clamp, easing: ease });
  const tag = spring({ frame, fps: 60, config: { damping: 200 } });
  return (
    <AbsoluteFill style={{ background: "#000" }}>
      <AbsoluteFill style={{ transform: `scale(${zoom + 0.05 * (1 - enter)}) translateX(${pan}px)`, filter: `blur(${(1 - enter) * 8}px)` }}>
        <Img src={staticFile(`montage-${i}.jpg`)} style={{ width: "100%", height: "100%", objectFit: "cover" }} />
        <AbsoluteFill style={{ clipPath: `inset(0 ${100 - wipe}% 0 0)` }}>
          <Img src={staticFile(`montage-${i}-after.jpg`)} style={{ width: "100%", height: "100%", objectFit: "cover" }} />
        </AbsoluteFill>
        {wipe > 0 && wipe < 100 && <div style={{ position: "absolute", top: 0, bottom: 0, left: `${wipe}%`, width: 4, background: "#fff", boxShadow: "0 0 40px #fff" }} />}
      </AbsoluteFill>
      <AbsoluteFill style={{ background: "linear-gradient(180deg, rgba(0,0,0,0.0) 55%, rgba(0,0,0,0.65) 100%)" }} />
      <div style={{ position: "absolute", left: 90, bottom: 80, opacity: tag }}>
        <Reveal words={["Same", "palette.", { text: "Any", serif: true, color: C.text }, { text: "photo.", serif: true, color: C.text }]} size={92} weight={700} align="left" stagger={3} />
      </div>
      <div style={{ position: "absolute", right: 90, bottom: 96, display: "flex", alignItems: "center", gap: 22, opacity: tag }}>
        <div style={{ display: "flex", borderRadius: 12, overflow: "hidden", boxShadow: "0 10px 30px rgba(0,0,0,0.5)" }}>
          {palette.map((p, k) => <div key={k} style={{ width: 44, height: 44, background: p.hex }} />)}
        </div>
        <span style={{ fontFamily: mono, fontSize: 26, color: "rgba(255,255,255,0.85)" }}>{String(i + 1).padStart(2, "0")} / 06</span>
      </div>
    </AbsoluteFill>
  );
};

// 5. How: the painting's pixels fly into CIELAB, and k-means++ finds the centres.
const PLOT = { x: 1010, y: 210, w: 760, h: 760 };
const PAINT = { x: 170, y: 290, w: 430 };

export const Find: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const ph = PAINT.w * (data.sizes.painting[1] / data.sizes.painting[0]);
  const fly = (d: number) => interpolate(frame, [beats(1) + d, beats(4) + d], [0, 1], { ...clamp, easing: easeInOut });
  const steps = data.steps;
  const k0 = beats(5);
  const per = Math.max(6, Math.floor(beats(4) / steps.length));
  const step = Math.min(steps.length - 1, Math.max(0, Math.floor((frame - k0) / per)));
  const f = Math.min(1, Math.max(0, ((frame - k0) % per) / per));
  const settled = frame - k0 > per * steps.length;
  const centres = steps[step].map((c, j) => {
    const next = steps[Math.min(step + 1, steps.length - 1)][j];
    const e = ease(f);
    return { x: c.p[0] + (next.p[0] - c.p[0]) * e, y: c.p[1] + (next.p[1] - c.p[1]) * e, c: settled ? next.c : c.c };
  });
  const axes = interpolate(frame, [beats(1), beats(2.5)], [0, 1], clamp);
  return (
    <CutIn>
      <Chapter n="01" title="Find the colours" />
      <div style={{ position: "absolute", left: 120, top: 178 }}>
        <Explain text="Every pixel becomes a point in CIELAB, a colour space built around human vision. Then k-means++ moves six centres until they settle." delay={beats(1)} width={860} size={28} />
      </div>
      <div style={{ position: "absolute", left: PAINT.x, top: PAINT.y, opacity: interpolate(frame, [beats(1), beats(3)], [1, 0.35], clamp) }}>
        <Card src="painting.jpg" width={PAINT.w} radius={22} />
      </div>
      <svg width={1920} height={1080} style={{ position: "absolute", inset: 0 }}>
        <g opacity={axes}>
          <line x1={PLOT.x} x2={PLOT.x + PLOT.w} y1={PLOT.y + PLOT.h / 2} y2={PLOT.y + PLOT.h / 2} stroke="rgba(255,255,255,0.14)" strokeWidth={1.5} />
          <line y1={PLOT.y} y2={PLOT.y + PLOT.h} x1={PLOT.x + PLOT.w / 2} x2={PLOT.x + PLOT.w / 2} stroke="rgba(255,255,255,0.14)" strokeWidth={1.5} />
          {[["green", PLOT.x, PLOT.y + PLOT.h / 2 - 16, "start"], ["red", PLOT.x + PLOT.w, PLOT.y + PLOT.h / 2 - 16, "end"],
            ["yellow", PLOT.x + PLOT.w / 2 + 14, PLOT.y + 24, "start"], ["blue", PLOT.x + PLOT.w / 2 + 14, PLOT.y + PLOT.h - 10, "start"]].map(([t, x, y, a]) => (
            <text key={t as string} x={x as number} y={y as number} textAnchor={a as "start" | "end"} fill={C.muted} fontFamily={display} fontSize={22} fontWeight={500}>{t}</text>
          ))}
        </g>
        {data.dots.map((d, i) => {
          const p = fly((i % 60) * 0.45);
          const sx = PAINT.x + d.x * PAINT.w, sy = PAINT.y + d.y * ph;
          const tx = PLOT.x + d.p[0] * PLOT.w, ty = PLOT.y + d.p[1] * PLOT.h;
          const arc = Math.sin(p * Math.PI) * -90;
          return <circle key={i} cx={sx + (tx - sx) * p} cy={sy + (ty - sy) * p + arc} r={3.6} fill={d.c} opacity={p === 0 ? 0 : frame > k0 ? 0.45 : 0.95} />;
        })}
        {frame >= k0 && centres.map((c, j) => {
          const pop = bouncy(frame, fps, k0 + j * 3);
          const glow = settled ? interpolate(frame, [k0 + per * steps.length, k0 + per * steps.length + 20], [0, 1], clamp) : 0;
          const cx = PLOT.x + c.x * PLOT.w, cy = PLOT.y + c.y * PLOT.h;
          return (
            <g key={j} transform={`translate(${cx} ${cy}) scale(${pop})`}>
              <circle r={30 + 12 * glow} fill={c.c} opacity={0.25 * glow} />
              <circle r={22} fill="#fff" />
              <circle r={17} fill={c.c} />
            </g>
          );
        })}
      </svg>
      <div style={{ position: "absolute", left: PAINT.x, top: PAINT.y + ph + 36 }}>
        <Label delay={beats(1.5)}>Every pixel, placed in CIELAB</Label>
        <div style={{ height: 14 }} />
        <Label delay={k0} accent>{settled ? "k-means++ · settled" : frame >= k0 ? `k-means++ · step ${step + 1}` : "k-means++"}</Label>
      </div>
    </CutIn>
  );
};

// 6. How: optimal transport between the church's colours and the palette.
export const Match: React.FC = () => {
  const frame = useCurrentFrame();
  const L = 740, R = 1124, W = 56, top = 280, H = 600, gap = 10;
  const tShares = data.target.map((t) => t.share);
  const sShares = palette.map((p) => p.share);
  const sum = (a: number[]) => a.reduce((x, y) => x + y, 0);
  const tl = tShares.map((s) => (s / sum(tShares)) * (H - gap * 5));
  const sr = sShares.map((s) => (s / sum(sShares)) * (H - gap * 5));
  const ly = tl.map((_, i) => top + sum(tl.slice(0, i)) + gap * i);
  const ry = sr.map((_, i) => top + sum(sr.slice(0, i)) + gap * i);
  const lpos = [...ly], rpos = [...ry];
  const rowSum = (i: number) => sum(data.flows.filter((f) => f.from === i).map((f) => f.mass));
  const colSum = (j: number) => sum(data.flows.filter((f) => f.to === j).map((f) => f.mass));
  const slices = data.flows.map((f) => ({ ...f, l0: 0, l1: 0, r0: 0, r1: 0 }));
  for (const s of slices) { const h = (s.mass / rowSum(s.from)) * tl[s.from]; s.l0 = lpos[s.from]; s.l1 = s.l0 + h; lpos[s.from] += h; }
  for (const s of [...slices].sort((a, b) => a.to - b.to || a.from - b.from)) { const h = (s.mass / colSum(s.to)) * sr[s.to]; s.r0 = rpos[s.to]; s.r1 = s.r0 + h; rpos[s.to] += h; }
  const order = [...slices].sort((a, b) => b.mass - a.mass);
  const bars = interpolate(frame, [6, 30], [0, 1], { ...clamp, easing: ease });
  const curve = (x0: number, y0: number, x1: number, y1: number) => `C ${(x0 + x1) / 2} ${y0}, ${(x0 + x1) / 2} ${y1}, ${x1} ${y1}`;
  return (
    <CutIn>
      <Chapter n="02" title="Match them" />
      <div style={{ position: "absolute", left: 120, top: 178 }}>
        <Explain text="The photo's colours, on the left, are paired with the palette's, on the right." delay={beats(1)} width={900} size={28} />
      </div>
      <div style={{ position: "absolute", left: L - 40, width: W + 80, top: top - 46, textAlign: "center", fontFamily: display, fontWeight: 600, fontSize: 22, color: C.muted, opacity: bars }}>Photo</div>
      <div style={{ position: "absolute", left: R - 40, width: W + 80, top: top - 46, textAlign: "center", fontFamily: display, fontWeight: 600, fontSize: 22, color: C.muted, opacity: bars }}>Palette</div>
      <div style={{ position: "absolute", left: 170, top: top + H / 2 - 170, transform: `rotate(-3deg) scale(${0.9 + 0.1 * bars})`, opacity: bars }}>
        <Card src="church.jpg" width={440} radius={22} />
      </div>
      <div style={{ position: "absolute", left: 1330, top: top + H / 2 - 220, transform: `rotate(3deg) scale(${0.9 + 0.1 * bars})`, opacity: bars }}>
        <Card src="painting.jpg" width={340} radius={22} />
      </div>
      <svg width={1920} height={1080} style={{ position: "absolute", inset: 0 }}>
        {order.map((s, n) => {
          const p = interpolate(frame, [beats(1.5) + n * 7, beats(1.5) + n * 7 + 48], [0, 1], { ...clamp, easing: easeInOut });
          if (p <= 0) return null;
          const x0 = L + W, x1 = R;
          const d = `M ${x0} ${s.l0} ${curve(x0, s.l0, x1, s.r0)} L ${x1} ${s.r1} ${curve(x1, s.r1, x0, s.l1)} Z`;
          return (
            <g key={n}>
              <defs><clipPath id={`c${n}`}><rect x={x0} y={0} width={(x1 - x0) * p} height={1080} /></clipPath></defs>
              <path d={d} fill={palette[s.to].hex} opacity={0.82} clipPath={`url(#c${n})`} />
            </g>
          );
        })}
        {tl.map((h, i) => <rect key={`l${i}`} x={L} y={ly[i]} width={W} height={h * bars} rx={8} fill={data.target[i].hex} />)}
        {sr.map((h, i) => <rect key={`r${i}`} x={R} y={ry[i]} width={W} height={h * bars} rx={8} fill={palette[i].hex} />)}
      </svg>
      <div style={{ position: "absolute", left: 0, right: 0, bottom: 84, display: "flex", justifyContent: "center" }}>
        <Reveal words={["Optimal", "transport:", { text: "the cheapest way", serif: true, color: C.accent }, "from", "one", "set", "of", "colours", "to", "the", "other."]}
          delay={beats(5)} size={44} weight={600} stagger={2} tracking={-0.02} />
      </div>
    </CutIn>
  );
};

// 7. How: repaint, with a slider sweep.
export const Repaint: React.FC = () => {
  const frame = useCurrentFrame();
  const cut = interpolate(frame, [beats(1), beats(4), beats(5.5), beats(7.5)], [0, 100, 100, 52], { ...clamp, easing: easeInOut });
  const zoom = interpolate(frame, [0, beats(10)], [1, 1.05], clamp);
  const w = 1360, h = w * (data.sizes.church[1] / data.sizes.church[0]);
  const shown = Math.min(h, 700);
  return (
    <CutIn>
      <Chapter n="03" title="Repaint" />
      <div style={{ position: "absolute", left: 120, top: 178 }}>
        <Explain text="Every pixel moves with its colour, so the shading, texture and edges of the photo survive." delay={beats(1)} width={820} size={28} />
      </div>
      <AbsoluteFill style={{ justifyContent: "center", alignItems: "center", paddingTop: 200 }}>
        <div style={{ position: "relative", width: w, height: shown, borderRadius: 26, overflow: "hidden", transform: `scale(${zoom})`,
          boxShadow: "0 50px 120px rgba(0,0,0,0.55), 0 0 0 1px rgba(255,255,255,0.08)" }}>
          <Img src={staticFile("church.jpg")} style={{ position: "absolute", width: w, top: (shown - h) / 2 }} />
          <div style={{ position: "absolute", inset: 0, clipPath: `inset(0 ${100 - cut}% 0 0)` }}>
            <Img src={staticFile("church-after.jpg")} style={{ position: "absolute", width: w, top: (shown - h) / 2 }} />
          </div>
          <div style={{ position: "absolute", top: 0, bottom: 0, left: `${cut}%`, width: 3, background: "#fff", boxShadow: "0 0 30px rgba(255,255,255,0.8)", opacity: cut > 0 && cut < 100 ? 1 : 0 }} />
          <div style={{ position: "absolute", left: 28, top: 26 }}><Label delay={beats(1)} accent>After</Label></div>
          <div style={{ position: "absolute", right: 28, top: 26, opacity: interpolate(cut, [80, 95], [1, 0], clamp) }}><Label delay={beats(0.5)}>Before</Label></div>
        </div>
      </AbsoluteFill>
      <div style={{ position: "absolute", right: 120, top: 100 }}>
        <Reveal words={["Shading", "kept.", { text: "Edges", serif: true, color: C.accent }, { text: "kept.", serif: true, color: C.accent }]} delay={beats(4.5)} size={56} weight={700} align="left" stagger={3} />
      </div>
    </CutIn>
  );
};

// 8. The real app, as a guided tour: each step is a title and one line on the left, the recording on the right
// at its real speed, with the camera easing in and a spotlight on the part being used.
const VIEW = { w: 1180, h: 664 };
const WIN = { x: 640, y: 196 };
type W = string | { text: string; serif?: boolean; color?: string };
const STEPS: Record<string, { title: W[]; text: string }> = {
  load: { title: ["Drop", "in", "any", { text: "picture.", serif: true, color: C.accent }],
    text: "A painting, a photo or a screenshot. Everything runs in your browser, so nothing is uploaded." },
  compare: { title: ["Drag", "to", { text: "compare.", serif: true, color: C.accent }],
    text: "Slide between the original and the repaint to see exactly what changed." },
  palette: { title: ["Edit,", "lock,", { text: "auto-size.", serif: true, color: C.accent }],
    text: "Change any colour, lock the ones you like, or let it decide how many colours the picture really has." },
  export: { title: ["Export", { text: "anywhere.", serif: true, color: C.accent }],
    text: "CSS, Tailwind, SCSS and design tokens for Figma, or swatch files for Adobe apps and GIMP." },
  contrast: { title: ["Fix", "contrast", "in", { text: "one click.", serif: true, color: C.accent }],
    text: "Every pair of colours is checked against WCAG 2.2, with the nearest colour that passes." },
};
const SHOT = beats(8);

const Shot: React.FC<{ index: number }> = ({ index }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const shot = app.shots[index];
  const end = index + 1 < app.shots.length ? app.shots[index + 1].at : app.length;
  const length = SHOT / fps;
  const rate = Math.min(1.2, Math.max(0.55, (end - shot.at) / length));
  const from = Math.max(shot.at, end - length * rate - 0.05);
  const focus = shot.focus;
  let scale = 1, tx = 0, ty = 0;
  if (focus) {
    const [fx, fy, fw, fh] = focus;
    scale = Math.min(1.5, 0.86 / fw, 0.86 / fh);
    tx = (0.5 - (fx + fw / 2)) * VIEW.w * scale;
    ty = (0.5 - (fy + fh / 2)) * VIEW.h * scale;
  }
  // Start wide for a moment so you see where you are, then move in.
  const cam = spring({ frame: frame - 18, fps, config: { damping: 200, stiffness: 40, mass: 1.2 } });
  const s = 1 + (scale - 1) * cam;
  const light = spring({ frame: frame - 50, fps, config: { damping: 200, stiffness: 90 } });
  const pad = 10;
  return (
    <AbsoluteFill style={{ transform: `translate(${tx * cam}px, ${ty * cam}px) scale(${s})` }}>
      <OffthreadVideo src={staticFile("app.mp4")} trimBefore={Math.round(from * fps)} playbackRate={rate} muted style={{ width: "100%", height: "100%" }} />
      {focus && (
        <div style={{ position: "absolute", left: focus[0] * VIEW.w - pad, top: focus[1] * VIEW.h - pad, width: focus[2] * VIEW.w + 2 * pad, height: focus[3] * VIEW.h + 2 * pad,
          borderRadius: 14, boxShadow: `0 0 0 3000px rgba(6,7,10,${0.5 * light}), 0 0 40px rgba(51,140,237,${0.35 * light})`,
          border: `${2.5 / scale}px solid rgba(51,140,237,${0.9 * light})` }} />
      )}
    </AbsoluteFill>
  );
};

export const Product: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const enter = spring({ frame, fps, config: { damping: 200, stiffness: 50 } });
  const shots = timeline.productShots;
  const current = Math.max(0, shots.filter((b) => frame >= beats(b)).length - 1);
  const ry = -9 + 4 * enter, rx = 3 * (1 - enter) + 1;
  // A small punch-in on every step change, so each new step reads as a cut.
  const local = frame - beats(shots[current]);
  const punch = current > 0 ? interpolate(local, [0, 14], [1.025, 1], { ...clamp, easing: ease }) : 1;
  return (
    <AbsoluteFill style={{ perspective: 2600 }}>
      {/* The step list: a numbered counter and five progress bars. */}
      <div style={{ position: "absolute", left: 120, top: 250, display: "flex", alignItems: "center", gap: 18, opacity: enter }}>
        <span style={{ fontFamily: mono, fontSize: 24, color: C.accent }}>{String(current + 1).padStart(2, "0")}</span>
        <span style={{ fontFamily: mono, fontSize: 24, color: "#5c5e68" }}>/ 05</span>
        <div style={{ display: "flex", gap: 8, marginLeft: 12 }}>
          {shots.map((b, i) => {
            const fill = interpolate(frame, [beats(b), beats(b) + SHOT], [0, 1], clamp);
            return (
              <div key={i} style={{ width: 52, height: 4, borderRadius: 2, background: C.line, overflow: "hidden" }}>
                <div style={{ width: `${fill * 100}%`, height: "100%", background: i === current ? C.accent : "#6c6e78" }} />
              </div>
            );
          })}
        </div>
      </div>
      {shots.map((b, i) => {
        const step = STEPS[app.shots[i].name];
        return (
          <Sequence key={i} from={beats(b)} durationInFrames={SHOT} layout="none">
            <div style={{ position: "absolute", left: 120, top: 320, width: 460 }}>
              <Reveal words={step.title} delay={6} size={72} weight={700} align="left" stagger={3} out={SHOT - 14} style={{ width: 460 }} />
              <div style={{ height: 30 }} />
              <Explain text={step.text} delay={20} width={440} size={28} out={SHOT - 14} />
            </div>
          </Sequence>
        );
      })}
      <div style={{ position: "absolute", left: WIN.x, top: WIN.y, width: VIEW.w, transformStyle: "preserve-3d", transformOrigin: "left center",
        transform: `rotateY(${ry}deg) rotateX(${rx}deg) translateX(${(1 - enter) * 200}px) scale(${punch})`, opacity: Math.min(1, enter * 1.5) }}>
        <div style={{ height: 42, background: "#1d1e25", borderRadius: "18px 18px 0 0", border: `1px solid ${C.line}`, borderBottom: "none", display: "flex", alignItems: "center", padding: "0 18px", gap: 9 }}>
          {["#ff5f57", "#febc2e", "#28c840"].map((c) => <div key={c} style={{ width: 12, height: 12, borderRadius: "50%", background: c }} />)}
          <div style={{ margin: "0 auto", padding: "5px 20px", borderRadius: 10, background: "#121318", fontFamily: display, fontWeight: 500, fontSize: 16, color: C.muted, transform: "translateX(-30px)" }}>
            marrkann08-max.github.io/palette-thief
          </div>
        </div>
        <div style={{ position: "relative", width: VIEW.w, height: VIEW.h, overflow: "hidden", borderRadius: "0 0 18px 18px", border: `1px solid ${C.line}`, borderTop: "none",
          boxShadow: "0 60px 140px rgba(0,0,0,0.6), 0 0 120px rgba(51,140,237,0.12)", background: C.bg }}>
          {shots.map((b, i) => (
            <Sequence key={i} from={beats(b)} durationInFrames={SHOT}>
              <Shot index={i} />
            </Sequence>
          ))}
        </div>
      </div>
    </AbsoluteFill>
  );
};

// 9. A bento grid of everything else.
const Tile: React.FC<{ delay: number; style: React.CSSProperties; children: React.ReactNode }> = ({ delay, style, children }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const s = spring({ frame: frame - delay, fps, config: { damping: 18, stiffness: 160, mass: 0.8 } });
  return (
    <div style={{ position: "absolute", background: "linear-gradient(180deg, #1b1c23 0%, #15161c 100%)", border: `1px solid ${C.line}`, borderRadius: 28, padding: 34,
      boxShadow: "0 30px 80px rgba(0,0,0,0.35)", opacity: Math.min(1, s * 1.4), transform: `translateY(${(1 - s) * 60}px) scale(${0.94 + 0.06 * s})`, overflow: "hidden", ...style }}>
      {children}
    </div>
  );
};

const TileTitle: React.FC<{ children: React.ReactNode; size?: number }> = ({ children, size = 40 }) => (
  <div style={{ fontFamily: display, fontWeight: 700, fontSize: size, letterSpacing: "-0.035em", color: C.text, lineHeight: 1.05 }}>{children}</div>
);
const Small: React.FC<{ children: React.ReactNode }> = ({ children }) => <div style={{ fontFamily: display, fontSize: 22, color: C.muted, marginTop: 10, lineHeight: 1.35 }}>{children}</div>;

export const Bento: React.FC = () => {
  const d = (i: number) => beats(0.75) + i * Math.round(BEAT * 0.6);
  const tokens = `{\n  "painting": {\n    "$type": "color",\n    "1": { "$value": {\n      "hex": "${palette[0].hex}" } },\n    "2": { "$value": {\n      "hex": "${palette[1].hex}" } }`;
  return (
    <CutIn>
      <div style={{ position: "absolute", left: 0, right: 0, top: 70 }}>
        <Reveal words={["Everywhere", "you", { text: "work.", serif: true, color: C.accent }]} size={88} weight={700} stagger={3} />
      </div>
      <Tile delay={d(0)} style={{ left: 120, top: 230, width: 640, height: 720 }}>
        <TileTitle>Design tokens</TileTitle>
        <Small>W3C format for Figma (Tokens Studio) and Style Dictionary. Also CSS, Tailwind, SCSS, Adobe ASE and GIMP.</Small>
        <pre style={{ fontFamily: mono, fontSize: 22, lineHeight: 1.5, color: "#c9d1d9", marginTop: 30, background: "#0b0c10", borderRadius: 18, padding: 24, border: `1px solid ${C.line}` }}>
          {tokens}
        </pre>
      </Tile>
      <Tile delay={d(1)} style={{ left: 790, top: 230, width: 460, height: 345 }}>
        <TileTitle>WCAG 2.2 contrast</TileTitle>
        <Small>Every pair checked, with the nearest readable fix.</Small>
        <div style={{ display: "flex", gap: 12, marginTop: 26 }}>
          {[["4.8", "AA"], ["7.4", "AAA"], ["2.1", "✕"]].map(([r, l], i) => (
            <div key={i} style={{ flex: 1, height: 96, borderRadius: 16, background: palette[i + 1].hex, display: "flex", alignItems: "center", justifyContent: "center",
              fontFamily: display, fontWeight: 700, fontSize: 28, color: i === 2 ? "#fff" : "#0f1014" }}>{r} {l}</div>
          ))}
        </div>
      </Tile>
      <Tile delay={d(2)} style={{ left: 1280, top: 230, width: 520, height: 345 }}>
        <TileTitle>Python + CLI</TileTitle>
        <div style={{ fontFamily: mono, fontSize: 22, color: C.text, marginTop: 30, whiteSpace: "nowrap", background: "#0b0c10", borderRadius: 14, padding: "16px 20px", border: `1px solid ${C.line}` }}>
          <span style={{ color: C.accent }}>$</span> pip install palette-thief
        </div>
        <Small>Palettes, transfer, video, contrast.</Small>
      </Tile>
      <Tile delay={d(3)} style={{ left: 790, top: 605, width: 330, height: 345 }}>
        <TileTitle>npm</TileTitle>
        <Small>The same algorithms in JavaScript, with types.</Small>
      </Tile>
      <Tile delay={d(4)} style={{ left: 1150, top: 605, width: 320, height: 345 }}>
        <TileTitle>GitHub Action</TileTitle>
        <Small>A palette from any image, in any workflow.</Small>
      </Tile>
      <Tile delay={d(5)} style={{ left: 1500, top: 605, width: 300, height: 345, background: "linear-gradient(160deg, rgba(51,140,237,0.35), rgba(51,140,237,0.08))", borderColor: "rgba(51,140,237,0.5)" }}>
        <TileTitle>Free & open source</TileTitle>
        <Small>MIT. Works offline.</Small>
      </Tile>
    </CutIn>
  );
};

// 10. The end card.
export const End: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const logo = spring({ frame, fps, config: { damping: 12, stiffness: 140, mass: 0.8 } });
  const fade = interpolate(frame, [beats(10), beats(12)], [0, 1], clamp);
  return (
    <AbsoluteFill>
      <AbsoluteFill style={{ justifyContent: "center", alignItems: "center", flexDirection: "column", gap: 0, paddingBottom: 80 }}>
        <Img src={staticFile("logo.png")} style={{ width: 132, height: 132, borderRadius: 30, transform: `scale(${logo})`, boxShadow: "0 30px 80px rgba(51,140,237,0.35)" }} />
        <div style={{ height: 34 }} />
        <Reveal words={["Palette", "Thief"]} delay={8} size={150} weight={800} tracking={-0.055} />
        <div style={{ height: 8 }} />
        <Reveal words={[{ text: "Steal the colours of one picture.", serif: true, color: C.muted }, { text: "Repaint another.", serif: true, color: C.text }]} delay={beats(1)} size={50} stagger={6} />
        <div style={{ height: 44 }} />
        <Label delay={beats(2)} accent style={{ fontSize: 30, padding: "14px 30px" }}>marrkann08-max.github.io/palette-thief</Label>
        <div style={{ height: 26 }} />
        <div style={{ fontFamily: mono, fontSize: 26, color: C.muted, opacity: interpolate(frame, [beats(2.5), beats(3.2)], [0, 1], clamp) }}>
          pip install palette-thief&nbsp;&nbsp;·&nbsp;&nbsp;npm install palette-thief
        </div>
      </AbsoluteFill>
      <div style={{ position: "absolute", left: 160, right: 160, bottom: 40, textAlign: "center", fontFamily: display, fontSize: 16, lineHeight: 1.5, color: "#6c6e78",
        opacity: interpolate(frame, [beats(3), beats(4)], [0, 1], clamp) }}>
        Photos via Wikimedia Commons: {data.credits.join(" · ")}. Music: original, made in code.
      </div>
      <AbsoluteFill style={{ background: "#000", opacity: fade }} />
    </AbsoluteFill>
  );
};
