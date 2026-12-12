import React from "react";
import { AbsoluteFill, Easing, Img, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { bloque, contenido } from "../contenido";
import { CIERRE as S } from "../contenido/sincronia";
import { COLOR, FUENTE_TEXTO } from "../tema";
import { Escena, entrada, estiloTexto, estiloTitulo } from "./comunes";

// Cierre: logo de la app (ícono original) + frase + "un proyecto de" con el logo del equipo 4dotsIA.
export const Cierre: React.FC<{ readonly fundido?: number }> = ({ fundido = 0 }) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames } = useVideoConfig();
  const b = bloque("cierre");
  const frase = b.subtitulo || contenido.frase_pitch;
  const pop = spring({ frame: frame - 4, fps, config: { damping: 14, stiffness: 120 } });
  const salida = interpolate(frame, [durationInFrames - 18, durationInFrames], [1, 0], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const brillo = interpolate(frame, [0, durationInFrames], [0.35, 0.6], { easing: Easing.inOut(Easing.quad) });

  return (
    <Escena fundido={fundido} fondo={COLOR.marinoProfundo}>
      <AbsoluteFill
        style={{
          background: `radial-gradient(circle at 50% 38%, rgba(255,155,92,${brillo * 0.35}) 0%, ${COLOR.marino} 38%, ${COLOR.marinoProfundo} 100%)`,
          opacity: salida,
          alignItems: "center",
          justifyContent: "center",
          gap: 34,
          textAlign: "center",
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 40, transform: `scale(${0.8 + 0.2 * pop})`, opacity: pop }}>
          <Img
            src={staticFile("marca/cotiza_carga_icono.svg")}
            style={{ width: 190, height: 190, borderRadius: 48, boxShadow: "0 30px 80px rgba(255,155,92,0.35)" }}
          />
          <h1 style={{ ...estiloTitulo, color: COLOR.crema, fontSize: 150, margin: 0 }}>{b.titulo}</h1>
        </div>
        <p
          style={{
            ...estiloTexto,
            color: COLOR.crema,
            fontSize: 46,
            maxWidth: 1400,
            margin: 0,
            textWrap: "balance",
            ...entrada(frame, Math.round((S.frase - b.inicio_s) * fps)),
          }}
        >
          {frase}
        </p>
        <div style={{ marginTop: 50, display: "flex", alignItems: "center", gap: 28, ...entrada(frame, Math.round((S.equipo - b.inicio_s) * fps)) }}>
          <span
            style={{
              fontFamily: FUENTE_TEXTO,
              fontWeight: 600,
              fontSize: 26,
              letterSpacing: "0.18em",
              textTransform: "uppercase",
              color: COLOR.texto2,
            }}
          >
            Un proyecto de
          </span>
          <Img src={staticFile("marca/equipo_4dotsia_logo.png")} style={{ height: 96 }} />
        </div>
        <div style={{
          position: "absolute", right: 84, bottom: 58, color: COLOR.crema,
          fontFamily: FUENTE_TEXTO, fontSize: 29, fontWeight: 600,
        }}>
          Voz: elevenlabs.io
        </div>
      </AbsoluteFill>
    </Escena>
  );
};
