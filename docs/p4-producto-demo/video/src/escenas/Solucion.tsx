import React from "react";
import { AbsoluteFill, Sequence, useCurrentFrame, useVideoConfig } from "remotion";
import { COLOR } from "../tema";
import { Escena } from "./comunes";
import { Camion3D } from "./solucion/Camion3D";
import { Telefono } from "./solucion/Telefono";

// SOLUCIÓN (20 s): 0–4 logo en el celular · 4–8 toma de foto · 8–12 detección y cotización · 12–20 carga 3D.
export const Solucion: React.FC<{ readonly fundido?: number }> = ({ fundido = 0 }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const s = frame / fps;
  return (
    <Escena fundido={fundido} fondo={COLOR.marino}>
      <AbsoluteFill
        style={{ background: `radial-gradient(circle at 70% 45%, #243C6B 0%, ${COLOR.marino} 55%, ${COLOR.marinoProfundo} 100%)` }}
      />
      <Sequence from={0} durationInFrames={Math.round(12.6 * fps)} layout="none">
        <Telefono />
      </Sequence>
      <Sequence from={Math.round(11.4 * fps)} layout="none">
        <Camion3D local={s} />
      </Sequence>
    </Escena>
  );
};
