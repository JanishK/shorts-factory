import React from "react";
import { Composition } from "remotion";
import { StageScene } from "./StageScene.jsx";

// One composition, "Short". The job file (same format the Three.js renderer reads) arrives as the `job` prop;
// size, fps and length come from it, so the pipeline does not change.
export const Root = () => (
  <Composition
    id="Short"
    component={StageScene}
    width={1080}
    height={1920}
    fps={30}
    durationInFrames={30}
    defaultProps={{ job: null, samples: 4 }}
    calculateMetadata={({ props }) => {
      const j = props.job;
      if (!j) return {};
      const fps = j.fps || 30;
      const dur = Number(j.duration_s || j.scenes[j.scenes.length - 1].end_s);
      return { fps, width: j.width || 1080, height: j.height || 1920, durationInFrames: Math.max(1, Math.ceil(dur * fps)) };
    }}
  />
);
