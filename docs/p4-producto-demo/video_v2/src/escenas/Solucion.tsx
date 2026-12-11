import React from "react";
import { AbsoluteFill, useCurrentFrame, useVideoConfig } from "remotion";
import { COLOR } from "../tema";
import { Escena, PasoDeEscena } from "./comunes";
import { Camion3D } from "./solucion/Camion3D";
import { Telefono } from "./solucion/Telefono";

export const Solucion: React.FC<{ readonly fundido?: number }> = ({ fundido = 0 }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const corte = Math.round(15.6 * fps);
  return (
    <Escena fundido={fundido} fondo={COLOR.marino}>
      <AbsoluteFill style={{ background: "radial-gradient(ellipse at 72% 45%, #314868, #13213C 62%, #0C1528 100%)" }} />
      {frame < corte ? <Telefono /> : <Camion3D local={frame / fps} />}
      <PasoDeEscena corte={corte} />
    </Escena>
  );
};
