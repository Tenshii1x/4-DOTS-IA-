import React from "react";
import { AbsoluteFill, Easing, interpolate, useCurrentFrame } from "remotion";
import { COLOR, FUENTE_TEXTO, FUENTE_TITULO } from "../tema";

// Contenedor de cada bloque: aparece con un fundido suave (la escena anterior queda debajo).
export const Escena: React.FC<{
  readonly children: React.ReactNode;
  readonly fundido: number;
  readonly fondo: string;
}> = ({ children, fundido, fondo }) => {
  const frame = useCurrentFrame();
  return (
    <AbsoluteFill
      style={{
        backgroundColor: fondo,
        opacity:
          fundido > 0
            ? interpolate(frame, [0, fundido], [0, 1], {
                extrapolateLeft: "clamp",
                extrapolateRight: "clamp",
                easing: Easing.bezier(0.33, 0, 0.2, 1),
              })
            : 1,
      }}
    >
      {children}
    </AbsoluteFill>
  );
};

// Animación de entrada estándar (sube + aparece), retrasada `desde` frames.
export const entrada = (frame: number, desde: number, dur = 18) => ({
  opacity: interpolate(frame, [desde, desde + dur], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  }),
  translate: interpolate(frame, [desde, desde + dur], ["0px 36px", "0px 0px"], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: Easing.bezier(0.16, 1, 0.3, 1),
  }),
});

// Etiqueta corta en mayúsculas sobre los títulos.
export const Etiqueta: React.FC<{
  readonly children: React.ReactNode;
  readonly color?: string;
  readonly style?: React.CSSProperties;
}> = ({ children, color = COLOR.naranja, style }) => (
  <div
    style={{
      fontFamily: FUENTE_TEXTO,
      fontWeight: 700,
      fontSize: 28,
      letterSpacing: "0.18em",
      textTransform: "uppercase",
      color,
      display: "flex",
      alignItems: "center",
      gap: 16,
      ...style,
    }}
  >
    <span style={{ width: 44, height: 4, borderRadius: 2, backgroundColor: color }} />
    {children}
  </div>
);

export const estiloTitulo: React.CSSProperties = {
  fontFamily: FUENTE_TITULO,
  fontWeight: 700,
  letterSpacing: "-0.02em",
  lineHeight: 1.04,
  margin: 0,
  textWrap: "balance",
};

export const estiloTexto: React.CSSProperties = {
  fontFamily: FUENTE_TEXTO,
  fontWeight: 500,
  lineHeight: 1.3,
  margin: 0,
};

export const PasoDeEscena: React.FC<{ readonly corte: number; readonly acento?: string }> = ({
  corte,
  acento = COLOR.naranja,
}) => {
  const frame = useCurrentFrame();
  const f = frame - corte;
  if (f < -12 || f > 16) return null;
  const avance = interpolate(f, [-12, 0, 16], [-2400, 0, 2400], { easing: Easing.inOut(Easing.cubic) });
  return (
    <AbsoluteFill style={{ overflow: "hidden", pointerEvents: "none" }}>
      <div style={{ position: "absolute", width: 2160, top: -80, bottom: -80, left: -120, background: COLOR.marinoProfundo, borderInline: `20px solid ${acento}`, transform: `translateX(${avance}px) skewX(-10deg)` }} />
    </AbsoluteFill>
  );
};

