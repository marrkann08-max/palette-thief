// The design system of the video: the site's colours, three fonts, and the motion every scene shares.
import React from "react";
import { AbsoluteFill, Easing, Img, interpolate, random, spring, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { loadFont as loadDisplay } from "@remotion/google-fonts/InterTight";
import { loadFont as loadSerif } from "@remotion/google-fonts/InstrumentSerif";
import { loadFont as loadMono } from "@remotion/google-fonts/JetBrainsMono";
import timeline from "./timeline.json";

export const display = loadDisplay("normal", { weights: ["400", "500", "600", "700", "800"], subsets: ["latin", "latin-ext"] }).fontFamily;
export const serif = loadSerif("italic", { weights: ["400"], subsets: ["latin", "latin-ext"] }).fontFamily;
export const mono = loadMono("normal", { weights: ["400", "500"], subsets: ["latin"] }).fontFamily;

// docs/index.html
export const C = {
  bg: "#0f1014",
  surface: "#17181e",
  surface2: "#1e1f27",
  line: "#2a2c36",
  text: "#efefef",
  muted: "#9c9c9c",
  accent: "#338ced",
};

export const BEAT = (60 / timeline.bpm) * timeline.fps; // frames per beat
export const beats = (n: number) => Math.round(n * BEAT);

export const ease = Easing.bezier(0.22, 1, 0.36, 1); // a quick, soft "out" curve
export const easeInOut = Easing.bezier(0.65, 0, 0.35, 1);

export const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;

export function useSpring(delay = 0, config = { damping: 200, stiffness: 160, mass: 0.9 }) {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  return spring({ frame: frame - delay, fps, config });
}

export function bouncy(frame: number, fps: number, delay = 0) {
  return spring({ frame: frame - delay, fps, config: { damping: 14, stiffness: 180, mass: 0.7 } });
}

// Background: the site's dark surface, two slow blue glows, a vignette and a little film grain.
export const Backdrop: React.FC<{ glow?: number }> = ({ glow = 1 }) => {
  const frame = useCurrentFrame();
  const t = frame / 60;
  return (
    <AbsoluteFill style={{ background: C.bg, overflow: "hidden" }}>
      <div style={{ position: "absolute", width: 1500, height: 1500, borderRadius: "50%", left: 980 + 160 * Math.sin(t * 0.21), top: -620 + 100 * Math.cos(t * 0.29),
        background: `radial-gradient(circle, rgba(51,140,237,${0.22 * glow}) 0%, rgba(51,140,237,0) 62%)` }} />
      <div style={{ position: "absolute", width: 1300, height: 1300, borderRadius: "50%", left: -520 + 130 * Math.cos(t * 0.17), top: 420 + 90 * Math.sin(t * 0.23),
        background: `radial-gradient(circle, rgba(31,84,160,${0.2 * glow}) 0%, rgba(31,84,160,0) 62%)` }} />
      <AbsoluteFill style={{ background: "radial-gradient(ellipse at center, rgba(0,0,0,0) 55%, rgba(0,0,0,0.55) 100%)" }} />
    </AbsoluteFill>
  );
};

export const Grain: React.FC = () => {
  const frame = useCurrentFrame();
  return (
    <AbsoluteFill style={{ pointerEvents: "none", opacity: 0.07, mixBlendMode: "overlay" }}>
      <svg width="1920" height="1080">
        <filter id="grain">
          <feTurbulence type="fractalNoise" baseFrequency="0.9" numOctaves="2" seed={frame % 12} stitchTiles="stitch" />
          <feColorMatrix type="saturate" values="0" />
        </filter>
        <rect width="1920" height="1080" filter="url(#grain)" />
      </svg>
    </AbsoluteFill>
  );
};

// Scenes used to blur in on their own; the cuts between them are now done by Transition, in Promo.
export const CutIn: React.FC<{ children: React.ReactNode }> = ({ children }) => <AbsoluteFill>{children}</AbsoluteFill>;

export type Kind = "cut" | "whip" | "push" | "zoom";
export const T = 16; // frames a transition takes; the outgoing scene stays on screen this long past its end

// One scene's way in and way out. The next scene starts on the beat and covers the outgoing one while both move:
// whip = a fast sideways pan with horizontal motion blur, push = the same upwards, zoom = fly through the old scene.
export const Transition: React.FC<{ kindIn: Kind; kindOut?: Kind; length: number; children: React.ReactNode }> = ({ kindIn, kindOut, length, children }) => {
  const frame = useCurrentFrame();
  const id = "mb" + React.useId().replace(/[^a-zA-Z0-9]/g, "");
  const p = interpolate(frame, [0, T], [0, 1], { ...clamp, easing: Easing.bezier(0.16, 1, 0.3, 1) });      // in: fast, then settles
  const q = interpolate(frame, [length, length + T], [0, 1], { ...clamp, easing: Easing.bezier(0.7, 0, 0.84, 0) }); // out: speeds up
  let x = 0, y = 0, scale = 1, opacity = 1, bx = 0, by = 0, blur = 0;
  const a = 1 - p;
  if (kindIn === "whip") { x += a * 1500; bx += a * 90; }
  if (kindIn === "push") { y += a * 900; by += a * 70; }
  if (kindIn === "zoom") { scale *= 0.72 + 0.28 * p; blur += a * 18; opacity *= Math.min(1, p * 1.6); }
  if (kindOut === "whip") { x -= q * 1500; bx += q * 90; }
  if (kindOut === "push") { y -= q * 900; by += q * 70; }
  if (kindOut === "zoom") { scale *= 1 + q * 1.6; blur += q * 22; opacity *= 1 - q; }
  if (kindOut === "cut" && frame >= length) opacity = 0;
  const motion = bx > 0.5 || by > 0.5;
  return (
    <AbsoluteFill style={{ transform: `translate(${x}px, ${y}px) scale(${scale})`, opacity,
      filter: [motion ? `url(#${id})` : "", blur > 0.3 ? `blur(${blur}px)` : ""].join(" ").trim() || undefined }}>
      {motion && (
        <svg width="0" height="0" style={{ position: "absolute" }}>
          <filter id={id} x="-10%" y="-10%" width="120%" height="120%"><feGaussianBlur stdDeviation={`${bx.toFixed(1)} ${by.toFixed(1)}`} /></filter>
        </svg>
      )}
      {children}
    </AbsoluteFill>
  );
};

// A soft light flash that rides over every whip and push, so the eye doesn't catch the seam.
export const Flash: React.FC<{ at: number; strength?: number }> = ({ at, strength = 0.18 }) => {
  const frame = useCurrentFrame();
  const o = interpolate(frame, [at - 4, at + 3, at + 18], [0, strength, 0], clamp);
  if (o <= 0) return null;
  return <AbsoluteFill style={{ pointerEvents: "none", mixBlendMode: "screen", opacity: o,
    background: "radial-gradient(ellipse at 70% 40%, rgba(120,180,255,1) 0%, rgba(51,140,237,0.4) 35%, rgba(0,0,0,0) 70%)" }} />;
};

type Word = string | { text: string; serif?: boolean; color?: string };

// Words slide up from behind a mask, one after another, sharpening as they arrive.
export const Reveal: React.FC<{
  words: Word[]; delay?: number; stagger?: number; size?: number; weight?: number; color?: string; align?: "center" | "left";
  out?: number; tracking?: number; lineHeight?: number; style?: React.CSSProperties;
}> = ({ words, delay = 0, stagger = 4, size = 120, weight = 700, color = C.text, align = "center", out, tracking = -0.045, lineHeight = 1.05, style }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const leave = out === undefined ? 0 : interpolate(frame, [out, out + 14], [0, 1], { ...clamp, easing: Easing.in(Easing.cubic) });
  return (
    <div style={{ display: "flex", flexWrap: "wrap", justifyContent: align === "center" ? "center" : "flex-start", columnGap: size * 0.24,
      fontFamily: display, fontSize: size, fontWeight: weight, letterSpacing: `${tracking}em`, lineHeight, color, ...style }}>
      {words.map((w, i) => {
        const word = typeof w === "string" ? { text: w } : w;
        const s = spring({ frame: frame - delay - i * stagger, fps, config: { damping: 200, stiffness: 140, mass: 0.8 } });
        const y = (1 - s) * 105 - leave * 105;
        return (
          <span key={i} style={{ display: "inline-block", overflow: "hidden", paddingBottom: size * 0.12, marginBottom: -size * 0.12, paddingRight: word.serif ? size * 0.06 : 0 }}>
            <span style={{ display: "inline-block", transform: `translateY(${y}%)`, filter: `blur(${(1 - s) * 8 + leave * 6}px)`, opacity: Math.min(1, s * 1.6) * (1 - leave),
              fontFamily: word.serif ? serif : display, fontStyle: word.serif ? "italic" : "normal", fontWeight: word.serif ? 400 : weight,
              letterSpacing: word.serif ? "-0.02em" : undefined, fontSize: word.serif ? size * 1.08 : size, color: word.color ?? color }}>
              {word.text}
            </span>
          </span>
        );
      })}
    </div>
  );
};

export const Label: React.FC<{ children: React.ReactNode; delay?: number; accent?: boolean; style?: React.CSSProperties }> = ({ children, delay = 0, accent, style }) => {
  const s = useSpring(delay);
  return (
    <div style={{ display: "inline-flex", alignItems: "center", gap: 10, padding: "10px 20px", borderRadius: 999, fontFamily: display, fontWeight: 600,
      fontSize: 24, letterSpacing: "-0.01em", color: C.text, background: accent ? "rgba(51,140,237,0.16)" : "rgba(30,31,39,0.85)",
      border: `1px solid ${accent ? "rgba(51,140,237,0.6)" : C.line}`, backdropFilter: "blur(12px)", opacity: s,
      transform: `translateY(${(1 - s) * 16}px) scale(${0.94 + 0.06 * s})`, ...style }}>
      {children}
    </div>
  );
};

// Chapter marker: "01" in mono and a title, top left.
export const Chapter: React.FC<{ n: string; title: string }> = ({ n, title }) => {
  const s = useSpring(2);
  return (
    <div style={{ position: "absolute", left: 120, top: 92, display: "flex", alignItems: "baseline", gap: 22 }}>
      <span style={{ fontFamily: mono, fontSize: 26, color: C.accent, opacity: s, letterSpacing: "0.04em" }}>{n}</span>
      <div style={{ width: 60 * s, height: 2, background: C.line, alignSelf: "center" }} />
      <Reveal words={title.split(" ")} delay={4} size={64} weight={700} align="left" stagger={3} />
    </div>
  );
};

export const Card: React.FC<{ src: string; width: number; height?: number; radius?: number; style?: React.CSSProperties; children?: React.ReactNode }> = ({ src, width, height, radius = 28, style, children }) => (
  <div style={{ position: "relative", width, height, borderRadius: radius, overflow: "hidden", boxShadow: "0 50px 120px rgba(0,0,0,0.55), 0 0 0 1px rgba(255,255,255,0.08)", ...style }}>
    <Img src={staticFile(src)} style={{ width: "100%", height: height ? "100%" : "auto", objectFit: "cover", display: "block" }} />
    {children}
  </div>
);

export const shake = (frame: number, amount: number, decay = 12) => {
  const k = Math.exp(-frame / decay) * amount;
  return { x: (random(`x${frame}`) - 0.5) * k, y: (random(`y${frame}`) - 0.5) * k };
};
