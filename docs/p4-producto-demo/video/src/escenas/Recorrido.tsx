import { ThreeCanvas } from "@remotion/three";
import React, { useMemo } from "react";
import { AbsoluteFill, Easing, interpolate, useCurrentFrame, useVideoConfig } from "remotion";
import { bloque, contenido, type Rotulo } from "../contenido";
import { ETIQUETAS } from "../contenido/etiquetas";
import { getPhoneLayout } from "../helpers/layout";
import { Celular } from "../three/Celular";
import { COLOR, FUENTE_TEXTO, MARGEN_Y } from "../tema";
import { Escena, Etiqueta, entrada, estiloTexto, estiloTitulo } from "./comunes";

export type InfoRecorrido = { src: string; ancho: number; alto: number } | null;

const ANCHO_3D = 1120;
const COL_X = 1170;
const COL_ANCHO = 640;

const Tarjeta: React.FC<{ readonly r: Rotulo; readonly frame: number; readonly fps: number }> = ({
  r,
  frame,
  fps,
}) => {
  const ini = r.inicio_s * fps;
  const fin = r.fin_s * fps;
  const esDecision = r.tipo === "decision";
  const acento = esDecision ? COLOR.naranja : COLOR.verde;
  return (
    <div
      style={{
        backgroundColor: COLOR.crema,
        borderRadius: 26,
        padding: "30px 36px 34px",
        borderLeft: `14px solid ${acento}`,
        boxShadow: "0 24px 60px rgba(0,0,0,0.35)",
        display: "flex",
        flexDirection: "column",
        gap: 16,
        opacity: interpolate(frame, [ini, ini + 10, fin - 10, fin], [0, 1, 1, 0], {
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
        }),
        translate: interpolate(frame, [ini, ini + 18], ["70px 0px", "0px 0px"], {
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
          easing: Easing.bezier(0.16, 1, 0.3, 1),
        }),
      }}
    >
      <span
        style={{
          alignSelf: "flex-start",
          padding: "8px 18px",
          borderRadius: 999,
          backgroundColor: esDecision ? COLOR.naranja : "transparent",
          border: esDecision ? "none" : `3px solid ${COLOR.verde}`,
          color: esDecision ? COLOR.marino : COLOR.verde,
          fontFamily: FUENTE_TEXTO,
          fontWeight: 700,
          fontSize: 24,
          letterSpacing: "0.08em",
          textTransform: "uppercase",
        }}
      >
        {esDecision ? `◆ ${ETIQUETAS.decision}` : ETIQUETAS.paso}
      </span>
      <span style={{ ...estiloTitulo, color: COLOR.marino, fontSize: 48, lineHeight: 1.12, fontWeight: 700 }}>
        {r.texto}
      </span>
    </div>
  );
};

export const Recorrido: React.FC<{
  readonly fundido?: number;
  readonly recorrido: InfoRecorrido;
}> = ({ fundido = 0, recorrido }) => {
  const frame = useCurrentFrame();
  const { fps, height, durationInFrames } = useVideoConfig();
  const b = bloque("recorrido");
  const duracionBloque = b.fin_s - b.inicio_s;
  const t = frame / fps;

  // Forma del celular: la del video si existe; si no, un celular vertical estándar.
  const aspecto = recorrido ? recorrido.ancho / recorrido.alto : 9 / 19.5;
  const layout = useMemo(
    () => getPhoneLayout(aspecto, aspecto < 1 ? 3.05 * aspecto : 3.9 / aspecto),
    [aspecto],
  );
  const aspectoPantalla = layout.screen.width / layout.screen.height;
  const anchoTextura = recorrido ? recorrido.ancho : 900;
  const altoTextura = recorrido ? recorrido.alto : Math.round(900 / aspectoPantalla);

  const activos = contenido.rotulos_recorrido.filter((r) => t >= r.inicio_s && t < r.fin_s);
  const progreso = interpolate(frame, [0, Math.min(durationInFrames, duracionBloque * fps)], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  return (
    <Escena fundido={fundido} fondo={COLOR.marino}>
      <AbsoluteFill
        style={{
          background: `radial-gradient(circle at 30% 50%, ${COLOR.marinoClaro} 0%, ${COLOR.marino} 50%, ${COLOR.marinoProfundo} 100%)`,
        }}
      />
      <div style={{ position: "absolute", left: 30, top: 0 }}>
        <ThreeCanvas linear width={ANCHO_3D} height={height} camera={{ position: [0, 0, 6.8], fov: 30 }}>
          <ambientLight intensity={1.4} />
          <pointLight position={[6, 6, 6]} intensity={40} />
          <Celular
            layout={layout}
            videoSrc={recorrido?.src ?? null}
            anchoTextura={anchoTextura}
            altoTextura={altoTextura}
          />
        </ThreeCanvas>
      </div>

      {/* Columna derecha: título del bloque + rótulos */}
      <div
        style={{
          position: "absolute",
          left: COL_X,
          top: MARGEN_Y,
          width: COL_ANCHO,
          display: "flex",
          flexDirection: "column",
          gap: 18,
        }}
      >
        <Etiqueta style={entrada(frame, 8)}>{ETIQUETAS.recorrido}</Etiqueta>
        <h2 style={{ ...estiloTitulo, color: COLOR.crema, fontSize: 66, ...entrada(frame, 14, 22) }}>
          {b.titulo}
        </h2>
        {b.subtitulo ? (
          <p style={{ ...estiloTexto, color: COLOR.texto2, fontSize: 34, ...entrada(frame, 24) }}>
            {b.subtitulo}
          </p>
        ) : null}
      </div>

      <div
        style={{
          position: "absolute",
          left: COL_X,
          top: 430,
          width: COL_ANCHO,
          display: "flex",
          flexDirection: "column",
          gap: 22,
        }}
      >
        {activos.map((r) => (
          <Tarjeta key={`${r.inicio_s}-${r.texto}`} r={r} frame={frame} fps={fps} />
        ))}
      </div>

      {/* Línea de tiempo del recorrido con las decisiones marcadas */}
      <div style={{ position: "absolute", left: COL_X, top: 860, width: COL_ANCHO, height: 30 }}>
        <div
          style={{
            position: "absolute",
            top: 12,
            left: 0,
            right: 0,
            height: 6,
            borderRadius: 3,
            backgroundColor: "rgba(244,241,234,0.18)",
          }}
        />
        <div
          style={{
            position: "absolute",
            top: 12,
            left: 0,
            width: `${progreso * 100}%`,
            height: 6,
            borderRadius: 3,
            backgroundColor: COLOR.crema,
          }}
        />
        {contenido.rotulos_recorrido.map((r) => (
          <div
            key={`m-${r.inicio_s}-${r.texto}`}
            style={{
              position: "absolute",
              top: r.tipo === "decision" ? 4 : 8,
              left: `calc(${(r.inicio_s / duracionBloque) * 100}% - ${r.tipo === "decision" ? 11 : 7}px)`,
              width: r.tipo === "decision" ? 22 : 14,
              height: r.tipo === "decision" ? 22 : 14,
              rotate: r.tipo === "decision" ? "45deg" : "0deg",
              borderRadius: r.tipo === "decision" ? 4 : 7,
              backgroundColor: r.tipo === "decision" ? COLOR.naranja : COLOR.verde,
              border: `2px solid ${COLOR.marino}`,
            }}
          />
        ))}
      </div>
    </Escena>
  );
};
