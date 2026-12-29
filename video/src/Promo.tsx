import React from "react";
import { AbsoluteFill, Audio, interpolate, Sequence, staticFile, useVideoConfig } from "remotion";
import { Backdrop, beats, Flash, Grain, Kind, T, Transition } from "./lib";
import { Bento, End, Find, Intro, Match, Montage, Painting, Product, Repaint, Steal } from "./Scenes";
import timeline from "./timeline.json";

const SCENES: Record<string, React.FC> = { intro: Intro, painting: Painting, steal: Steal, montage: Montage, find: Find, match: Match,
  repaint: Repaint, product: Product, bento: Bento, end: End };

export const TOTAL_BEATS = Math.max(...timeline.scenes.map((s) => s.beat + s.beats));

export const Promo: React.FC = () => {
  const { durationInFrames } = useVideoConfig();
  const scenes = timeline.scenes;
  return (
    <AbsoluteFill style={{ background: "#000" }}>
      <Backdrop />
      {scenes.map((s, i) => {
        const Scene = SCENES[s.id];
        const next = scenes[i + 1];
        const length = beats(s.beats);
        return (
          <Sequence key={s.id} from={beats(s.beat)} durationInFrames={length + (next ? T : 0)} name={s.id}>
            <Transition kindIn={s.in as Kind} kindOut={next?.in as Kind | undefined} length={length}>
              <Scene />
            </Transition>
          </Sequence>
        );
      })}
      {scenes.filter((s) => s.in === "whip" || s.in === "push").map((s) => <Flash key={s.id} at={beats(s.beat)} />)}
      <Grain />
      <Audio src={staticFile("music.wav")} volume={(f) => interpolate(f, [durationInFrames - 90, durationInFrames], [1, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" })} />
    </AbsoluteFill>
  );
};
