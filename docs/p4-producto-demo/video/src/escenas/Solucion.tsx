import { Video } from "@remotion/media";
import React from "react";
import { AbsoluteFill, Easing, interpolate, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { bloque, contenido, existe } from "../contenido";
import { ETIQUETAS } from "../contenido/etiquetas";
import { CargaAlCamion } from "../three/CargaAlCamion";
import { COLOR, FUENTE_TITULO, MARGEN_X } from "../tema";
import { Escena, Etiqueta, entrada, estiloTexto, estiloTitulo } from "./comunes";

const CLIP = "clips/solucion.mp4";

export const Solucion: React.FC<{ readonly fundido?: number }> = ({ fundido = 0 }) => {
  const frame = useCurrentFrame();
  const { fps, height, durationInFrames } = useVideoConfig();
  const b = bloque("solucion");
  const pasos = b.pasos ?? [];
  const conClip = existe(CLIP);
  // Los chips aparecen repartidos en el bloque (no dependen de segundos fijos).
  const inicioChips = Math.round(durationInFrames * 0.16);
  const pasoChips = Math.round((durationInFrames * 0.5) / Math.max(1, pasos.length));

  return (
    <Escena fundido={fundido} fondo={COLOR.crema}>
      {conClip ? (
        <>
          <Video
            name="Clip solución"
            src={staticFile(CLIP)}
            premountFor={fps}
            objectFit="cover"
            muted
            loop
            style={{ position: "absolute", width: "100%", height: "100%" }}
          />
          <AbsoluteFill
            style={{
              background: `linear-gradient(90deg, ${COLOR.crema}F7 0%, ${COLOR.crema}E6 52%, ${COLOR.crema}22 100%)`,
            }}
          />
        </>
      ) : (
        <AbsoluteFill
          style={{
            background: `radial-gradient(circle at 78% 50%, #FFFFFF 0%, ${COLOR.crema} 45%, ${COLOR.cremaOscuro} 100%)`,
          }}
        >
          <div style={{ position: "absolute", right: 0, top: 0 }}>
            <CargaAlCamion width={860} height={height} />
          </div>
        </AbsoluteFill>
      )}
      <AbsoluteFill
        style={{ padding: `0 ${MARGEN_X}px`, justifyContent: "center", width: 1200, gap: 34 }}
      >
        <Etiqueta color={COLOR.verde} style={entrada(frame, 4)}>
          {ETIQUETAS.solucion} · {b.titulo}
        </Etiqueta>
        <h1 style={{ ...estiloTitulo, color: COLOR.marino, fontSize: 64, lineHeight: 1.12, ...entrada(frame, 10, 22) }}>
          {contenido.frase_pitch}
        </h1>
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "1fr 1fr",
            gap: 18,
            marginTop: 18,
          }}
        >
          {pasos.map((p, i) => {
            const desde = inicioChips + i * pasoChips;
            const activo = interpolate(frame, [desde, desde + 12], [0, 1], {
              extrapolateLeft: "clamp",
              extrapolateRight: "clamp",
            });
            return (
              <div
                key={p}
                style={{
                  display: "flex",
                  alignItems: "center",
                  gap: 14,
                  padding: "16px 26px 16px 16px",
                  borderRadius: 999,
                  backgroundColor: COLOR.marino,
                  color: COLOR.crema,
                  boxShadow: "0 10px 30px rgba(19,32,59,0.18)",
                  opacity: activo,
                  scale: interpolate(frame, [desde, desde + 16], [0.85, 1], {
                    extrapolateLeft: "clamp",
                    extrapolateRight: "clamp",
                    easing: Easing.bezier(0.34, 1.56, 0.64, 1),
                  }),
                }}
              >
                <span
                  style={{
                    flex: "0 0 auto",
                    width: 50,
                    height: 50,
                    borderRadius: 25,
                    backgroundColor: COLOR.naranja,
                    color: COLOR.marino,
                    fontFamily: FUENTE_TITULO,
                    fontWeight: 700,
                    fontSize: 26,
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "center",
                  }}
                >
                  {i + 1}
                </span>
                <span style={{ ...estiloTexto, fontSize: 31, fontWeight: 600, whiteSpace: "nowrap" }}>{p}</span>
              </div>
            );
          })}
        </div>
      </AbsoluteFill>
    </Escena>
  );
};
