import { Video } from "@remotion/media";
import React from "react";
import { AbsoluteFill, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { bloque, existe } from "../contenido";
import { ETIQUETAS } from "../contenido/etiquetas";
import { CasaYCamion } from "../three/CasaYCamion";
import { COLOR, MARGEN_X } from "../tema";
import { Escena, Etiqueta, entrada, estiloTexto, estiloTitulo } from "./comunes";

const CLIP = "clips/problema.mp4";

export const Problema: React.FC<{ readonly fundido?: number }> = ({ fundido = 0 }) => {
  const frame = useCurrentFrame();
  const { fps, height } = useVideoConfig();
  const b = bloque("problema");
  const dolores = b.pasos ?? [];
  const conClip = existe(CLIP);

  return (
    <Escena fundido={fundido} fondo={COLOR.marino}>
      {conClip ? (
        <Video
          name="Clip problema"
          src={staticFile(CLIP)}
          premountFor={fps}
          objectFit="cover"
          muted
          loop
          style={{ position: "absolute", width: "100%", height: "100%" }}
        />
      ) : (
        <AbsoluteFill
          style={{
            background: `radial-gradient(circle at 74% 52%, ${COLOR.marinoClaro} 0%, ${COLOR.marino} 55%, ${COLOR.marinoProfundo} 100%)`,
          }}
        >
          <div style={{ position: "absolute", right: 0, top: 0 }}>
            <CasaYCamion width={940} height={height} />
          </div>
        </AbsoluteFill>
      )}
      {/* velo para legibilidad del texto */}
      <AbsoluteFill
        style={{
          background: conClip
            ? `linear-gradient(90deg, ${COLOR.marino}F2 0%, ${COLOR.marino}CC 48%, ${COLOR.marino}33 100%)`
            : `linear-gradient(90deg, ${COLOR.marino}E6 0%, ${COLOR.marino}99 45%, transparent 62%)`,
        }}
      />
      <AbsoluteFill
        style={{
          padding: `0 ${MARGEN_X}px`,
          justifyContent: "center",
          width: 1060,
          gap: 30,
          paddingBottom: 90,
        }}
      >
        <Etiqueta style={entrada(frame, 6)}>{ETIQUETAS.problema}</Etiqueta>
        <h1 style={{ ...estiloTitulo, color: COLOR.crema, fontSize: 96, ...entrada(frame, 12, 22) }}>
          {b.titulo}
        </h1>
        {b.subtitulo ? (
          <p style={{ ...estiloTexto, color: COLOR.texto2, fontSize: 40, ...entrada(frame, 30) }}>
            {b.subtitulo}
          </p>
        ) : null}
        <div style={{ display: "flex", flexDirection: "column", gap: 16, marginTop: 8 }}>
          {dolores.map((d, i) => (
            <div
              key={d}
              style={{
                display: "flex",
                alignItems: "center",
                gap: 26,
                ...entrada(frame, Math.round(2.4 * fps + i * 1.3 * fps)),
              }}
            >
              <span
                style={{
                  ...estiloTitulo,
                  flex: "0 0 auto",
                  width: 74,
                  height: 74,
                  borderRadius: 37,
                  border: `3px solid ${COLOR.naranja}`,
                  color: COLOR.naranja,
                  fontSize: 32,
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                }}
              >
                {String(i + 1).padStart(2, "0")}
              </span>
              <span style={{ ...estiloTexto, color: COLOR.crema, fontSize: 50, fontWeight: 600 }}>
                {d}
              </span>
            </div>
          ))}
        </div>
      </AbsoluteFill>
    </Escena>
  );
};
