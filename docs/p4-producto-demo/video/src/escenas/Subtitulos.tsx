import React from "react";
import { AbsoluteFill, interpolate, useCurrentFrame, useVideoConfig } from "remotion";
import type { SubtituloVoz } from "../contenido";
import { COLOR, FUENTE_TEXTO } from "../tema";

// Subtítulos de la voz en off, abajo y centrados. Tiempos absolutos (desde 0:00).
export const Subtitulos: React.FC<{ readonly lineas: SubtituloVoz[] }> = ({ lineas }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const t = frame / fps;
  const actual = lineas.find((l) => t >= l.inicio_s && t < l.fin_s);
  if (!actual) {
    return null;
  }
  const ini = actual.inicio_s * fps;
  const fin = actual.fin_s * fps;
  const opacidad = interpolate(frame, [ini, ini + 6, fin - 6, fin], [0, 1, 1, 0], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  return (
    <AbsoluteFill style={{ justifyContent: "flex-end", alignItems: "center", paddingBottom: 26 }}>
      <div
        style={{
          maxWidth: 1320,
          padding: "12px 28px",
          borderRadius: 18,
          backgroundColor: "rgba(12, 21, 40, 0.86)",
          color: COLOR.crema,
          fontFamily: FUENTE_TEXTO,
          fontWeight: 600,
          fontSize: 34,
          lineHeight: 1.25,
          textAlign: "center",
          textWrap: "balance",
          opacity: opacidad,
        }}
      >
        {actual.texto}
      </div>
    </AbsoluteFill>
  );
};
