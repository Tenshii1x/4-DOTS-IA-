import React from "react";
import { AbsoluteFill, useCurrentFrame, useVideoConfig } from "remotion";
import { Escena3D } from "../three/escena_problema/Escena3D";
import { ProblemaHud } from "../three/escena_problema/Hud";
import { COLOR } from "../tema";
import { Escena } from "./comunes";

export const Problema: React.FC<{ readonly fundido?: number }> = ({ fundido = 0 }) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const t = frame / fps;
  return (
    <Escena fundido={fundido} fondo={COLOR.marinoProfundo}>
      <Escena3D t={t} width={width} height={height} />
      <AbsoluteFill style={{
        background: "radial-gradient(ellipse at 48% 46%, transparent 25%, #070B16B3 100%), linear-gradient(0deg, #080B15 0%, #080B1500 41%)",
        boxShadow: "inset 0 40px #080B15, inset 0 -40px #080B15",
      }} />
      <ProblemaHud t={t} />
    </Escena>
  );
};
