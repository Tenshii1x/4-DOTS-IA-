import React from "react";
import { AbsoluteFill, useCurrentFrame, useVideoConfig } from "remotion";
import { Escena3D } from "../three/escena_problema/Escena3D";
import { tiempoDelPlano } from "../three/escena_problema/linea";
import { ProblemaHud } from "../three/escena_problema/Hud";
import { COLOR } from "../tema";
import { Escena } from "./comunes";

export const Problema: React.FC<{ readonly fundido?: number }> = ({ fundido = 0 }) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const t = tiempoDelPlano(frame / fps);
  return (
    <Escena fundido={fundido} fondo={COLOR.marinoProfundo}>
      <Escena3D t={t} width={width} height={height} />
      <AbsoluteFill style={{
        background: "radial-gradient(ellipse at 48% 44%, #080B1500 42%, #080B1566 100%)",
        boxShadow: "inset 0 35px #080B15, inset 0 -35px #080B15",
      }} />
      <ProblemaHud t={t} />
    </Escena>
  );
};
