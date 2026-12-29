import React from "react";
import { Composition } from "remotion";
import { beats } from "./lib";
import { Promo, TOTAL_BEATS } from "./Promo";
import timeline from "./timeline.json";

export const Root: React.FC = () => (
  <Composition id="Promo" component={Promo} durationInFrames={beats(TOTAL_BEATS)} fps={timeline.fps} width={1920} height={1080} />
);
