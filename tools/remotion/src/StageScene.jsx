import React, { useEffect, useLayoutEffect, useRef } from "react";
import { continueRender, delayRender, staticFile, useCurrentFrame, useVideoConfig } from "remotion";

// Draws the Spotlight Stage (the same Three.js kit the standalone renderer uses: beats, camera shots, scene worlds)
// into one canvas. Remotion owns the clock: every frame it asks the stage for exactly that moment (S.seek is pure),
// so frames can be rendered in parallel or in any order.
const loadScript = (src) => new Promise((res, rej) => { const e = document.createElement("script"); e.src = src; e.onload = res; e.onerror = () => rej(new Error("cannot load " + src)); document.body.appendChild(e); });

const FONTS = `
@font-face{font-family:Oswald;font-weight:500;src:url(${staticFile("fonts/oswald-500.woff2")})}
@font-face{font-family:Oswald;font-weight:700;src:url(${staticFile("fonts/oswald-700.woff2")})}
@font-face{font-family:"Playfair Display";font-weight:800;src:url(${staticFile("fonts/playfair-800.woff2")})}`;

export const StageScene = ({ job, samples }) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const canvasRef = useRef(null);
  const stage = useRef(null);
  const latest = useRef(0);
  latest.current = frame / fps;

  useEffect(() => {
    const h = delayRender("loading the stage", { timeoutInMilliseconds: 180000 });
    (async () => {
      try {
        const THREE = await import(/* webpackIgnore: true */ staticFile("three/three.module.js"));
        window.THREE = THREE;
        window.JOB = job;
        for (const s of ["stage.js", "envs.js", "camera.js", "spotlight.js"]) await loadScript(staticFile("stage/" + s));
        const S = await window.K.run(canvasRef.current, window.STYLES[0], { samples, width, height });
        stage.current = S;
        S.seek(latest.current);
      } catch (e) {
        console.error("stage failed:", e && e.stack || e);
        window.STAGE_ERROR = String(e && e.message || e);
      }
      continueRender(h);
    })();
  }, []);

  useLayoutEffect(() => { if (stage.current) stage.current.seek(frame / fps); }, [frame, fps]);

  return (
    <div style={{ width, height, background: "#000" }}>
      <style>{FONTS}</style>
      <canvas ref={canvasRef} width={width} height={height} style={{ width, height, display: "block" }} />
    </div>
  );
};
