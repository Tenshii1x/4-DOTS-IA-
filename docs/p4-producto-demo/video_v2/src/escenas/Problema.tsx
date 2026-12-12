import React from "react";
import { AbsoluteFill, useCurrentFrame, useVideoConfig } from "remotion";
import { Escena3D } from "../three/escena_problema/Escena3D";
import { tiempoDelPlano } from "../three/escena_problema/linea";
import { ProblemaHud } from "../three/escena_problema/Hud";
import { COLOR } from "../tema";
import { Escena } from "./comunes";
import { bloque } from "../contenido";
import { PROBLEMA as S } from "../contenido/sincronia";

export const Problema: React.FC<{ readonly fundido?: number }> = ({ fundido = 0 }) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const segundo = frame / fps;
  const fin = bloque("problema").fin_s;
  const t = tiempoDelPlano(segundo, fin);
  return (
    <Escena fundido={fundido} fondo={COLOR.marinoProfundo}>
      <Escena3D t={t} width={width} height={height}
        huecos={Math.max(0, Math.min(1, (segundo - S.huecos) / .34))}
        celular={Math.max(0, Math.min(1, (segundo - S.levantaCelular) / .66))} />
      <AbsoluteFill style={{
        background: "radial-gradient(ellipse at 48% 44%, #080B1500 42%, #080B1566 100%)",
        boxShadow: "inset 0 35px #080B15, inset 0 -35px #080B15",
      }} />
      <ProblemaHud segundo={segundo} />
    </Escena>
  );
};
