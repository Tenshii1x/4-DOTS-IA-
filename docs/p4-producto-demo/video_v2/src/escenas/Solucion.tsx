import React from "react";
import { AbsoluteFill, useCurrentFrame, useVideoConfig } from "remotion";
import { bloque, inicioFrames } from "../contenido";
import { SOLUCION as S } from "../contenido/sincronia";
import { COLOR } from "../tema";
import { Escena } from "./comunes";
import { Camion3D } from "./solucion/Camion3D";
import { Telefono } from "./solucion/Telefono";

export const Solucion: React.FC<{ readonly fundido?: number }> = ({ fundido = 0 }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const segundo = (frame + inicioFrames(bloque("solucion"), fps)) / fps;
  return (
    <Escena fundido={fundido} fondo={COLOR.marino}>
      <AbsoluteFill style={{ background: "radial-gradient(ellipse at 72% 45%, #314868, #13213C 62%, #0C1528 100%)" }} />
      {segundo < S.armado ? <Telefono segundo={segundo} /> : <Camion3D segundo={segundo} />}
    </Escena>
  );
};
