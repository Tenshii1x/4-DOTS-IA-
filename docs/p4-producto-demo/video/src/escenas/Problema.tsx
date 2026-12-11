import React from "react";
import { AbsoluteFill, useCurrentFrame, useVideoConfig } from "remotion";
import { bloque } from "../contenido";
import { Escena3D } from "../three/escena_problema/Escena3D";
import { ContadorViajes, Dudas, EtiquetaVacio, FraseFinal, Tarjetas } from "../three/escena_problema/Hud";
import { DURACION_BASE } from "../three/escena_problema/linea";
import { COLOR } from "../tema";
import { Escena } from "./comunes";

// PROBLEMA (0–22 s): una mudanza que sale mal. Diorama 3D + contador de viajes + furgón mal cargado.
// `t` está en segundos "de guion" (0–22); si cambia la duración del bloque, todo se estira igual.
export const Problema: React.FC<{ readonly fundido?: number }> = ({ fundido = 0 }) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const b = bloque("problema");
  const t = (frame / fps) * (DURACION_BASE / (b.fin_s - b.inicio_s));

  return (
    <Escena fundido={fundido} fondo={COLOR.marinoProfundo}>
      <Escena3D t={t} width={width} height={height} />
      {/* viñeta para dar profundidad y legibilidad */}
      <AbsoluteFill
        style={{
          background:
            "radial-gradient(ellipse at 50% 50%, transparent 55%, rgba(11,20,40,0.65) 100%), linear-gradient(180deg, rgba(11,20,40,0.45) 0%, transparent 22%)",
        }}
      />
      <Dudas t={t} />
      <ContadorViajes t={t} frame={frame} fps={fps} />
      <EtiquetaVacio t={t} fps={fps} frame={frame} />
      <Tarjetas t={t} fps={fps} pasos={b.pasos ?? ["Varios viajes", "Espacio vacío", "Precio a ojo"]} />
      <FraseFinal t={t} titulo={b.titulo} />
    </Escena>
  );
};
