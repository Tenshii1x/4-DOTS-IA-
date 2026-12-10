import { ThreeCanvas } from "@remotion/three";
import React from "react";
import { AbsoluteFill, Easing, interpolate, useCurrentFrame, useVideoConfig } from "remotion";
import { bloque, contenido } from "../contenido";
import { Camion, Luces } from "../three/Piezas";
import { COLOR, FUENTE_TEXTO } from "../tema";
import { Escena, entrada, estiloTexto, estiloTitulo } from "./comunes";

export const Cierre: React.FC<{ readonly fundido?: number }> = ({ fundido = 0 }) => {
  const frame = useCurrentFrame();
  const { durationInFrames } = useVideoConfig();
  const b = bloque("cierre");
  const frase = b.subtitulo || contenido.frase_pitch;
  const avance = interpolate(frame, [0, 45], [-5, 0], {
    extrapolateRight: "clamp",
    easing: Easing.bezier(0.16, 1, 0.3, 1),
  });
  const salida = interpolate(frame, [durationInFrames - 20, durationInFrames], [1, 0], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  return (
    <Escena fundido={fundido} fondo={COLOR.marinoProfundo}>
      <AbsoluteFill
        style={{
          background: `radial-gradient(circle at 50% 30%, ${COLOR.marinoClaro} 0%, ${COLOR.marino} 45%, ${COLOR.marinoProfundo} 100%)`,
          opacity: salida,
        }}
      >
        <div style={{ position: "absolute", left: (1920 - 900) / 2, top: 40 }}>
          <ThreeCanvas
            width={900}
            height={400}
            orthographic
            camera={{ position: [6, 4, 8], zoom: 62, near: 0.1, far: 100 }}
          >
            <Luces />
            <group position={[avance, -1.1, 0]} rotation={[0, interpolate(frame, [0, durationInFrames], [0.1, -0.25]), 0]}>
              <Camion />
            </group>
          </ThreeCanvas>
        </div>
        <AbsoluteFill
          style={{ alignItems: "center", justifyContent: "center", paddingTop: 300, gap: 30, textAlign: "center" }}
        >
          <h1 style={{ ...estiloTitulo, color: COLOR.crema, fontSize: 150, ...entrada(frame, 10, 24) }}>
            {b.titulo}
          </h1>
          <p
            style={{
              ...estiloTexto,
              color: COLOR.crema,
              fontSize: 44,
              maxWidth: 1400,
              textWrap: "balance",
              ...entrada(frame, 24),
            }}
          >
            {frase}
          </p>
          {b.equipo ? (
            <div
              style={{
                marginTop: 24,
                padding: "14px 34px",
                borderRadius: 999,
                backgroundColor: COLOR.naranja,
                color: COLOR.marino,
                fontFamily: FUENTE_TEXTO,
                fontWeight: 700,
                fontSize: 38,
                letterSpacing: "0.12em",
                ...entrada(frame, 40),
              }}
            >
              {b.equipo}
            </div>
          ) : null}
        </AbsoluteFill>
      </AbsoluteFill>
    </Escena>
  );
};
