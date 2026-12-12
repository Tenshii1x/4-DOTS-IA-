import React from "react";
import { AbsoluteFill, Easing, useCurrentFrame, useVideoConfig } from "remotion";
import { bloque, inicioFrames } from "../contenido";
import { SOLUCION as S } from "../contenido/sincronia";
import { COLOR } from "../tema";
import { Escena } from "./comunes";
import { Camion3D } from "./solucion/Camion3D";
import { Telefono } from "./solucion/Telefono";
import { ip } from "./solucion/util";

export const Solucion: React.FC<{ readonly fundido?: number }> = ({ fundido = 0 }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const segundo = (frame + inicioFrames(bloque("solucion"), fps)) / fps;
  const traslado = ip(segundo, [S.armado - .27, S.armado + .36], [0, 1], Easing.inOut(Easing.sin));
  const salidaTelefono = ip(segundo, [S.pedidoListo + .34, S.pedidoListo + .72], [0, 1]);
  return (
    <Escena fundido={fundido} fondo={COLOR.marino}>
      <AbsoluteFill style={{ background: "radial-gradient(ellipse at 72% 45%, #314868, #13213C 62%, #0C1528 100%)" }} />
      {segundo >= S.armado && <Camion3D segundo={segundo} titulo={salidaTelefono} />}
      {salidaTelefono < 1 && <Telefono segundo={segundo} traslado={traslado} salida={salidaTelefono} />}
    </Escena>
  );
};
