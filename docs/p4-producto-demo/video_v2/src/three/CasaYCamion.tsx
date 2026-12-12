import { ThreeCanvas } from "@remotion/three";
import React from "react";
import { Easing, interpolate, useCurrentFrame, useVideoConfig } from "remotion";
import { COLOR } from "../tema";
import { Caja, Camion, Casa, Luces, Suelo } from "./Piezas";

// Escena 3D de reemplazo del bloque Problema: casa + camión, giro lento de cámara
// (se gira el mundo; todo depende de useCurrentFrame()).
export const CasaYCamion: React.FC<{ readonly width: number; readonly height: number }> = ({
  width,
  height,
}) => {
  const frame = useCurrentFrame();
  const { durationInFrames } = useVideoConfig();
  const giro = interpolate(frame, [0, durationInFrames], [-0.95, -0.15]);
  const entrada = interpolate(frame, [0, 40], [0.82, 1], {
    extrapolateRight: "clamp",
    easing: Easing.bezier(0.16, 1, 0.3, 1),
  });
  // Cajas de la mudanza esperando, con un leve rebote.
  const rebote = (i: number) => Math.max(0, Math.sin((frame + i * 17) / 14)) * 0.12;
  return (
    <ThreeCanvas
      width={width}
      height={height}
      orthographic
      camera={{ position: [10, 8, 10], zoom: 88, near: 0.1, far: 100 }}
    >
      <Luces />
      <group rotation={[0, giro, 0]} scale={entrada} position={[0, -1.1, 0]}>
        <Suelo size={7.6} />
        <Casa position={[-1.6, 0, -1.2]} />
        <Camion position={[1.2, 0, 2.2]} rotation={[0, 0.15, 0]} />
        <Caja size={[0.55, 0.45, 0.55]} position={[-2.9, 0.23 + rebote(0), 1.3]} color={COLOR.carton} />
        <Caja size={[0.45, 0.4, 0.45]} position={[-2.2, 0.2 + rebote(1), 1.9]} color={COLOR.carton} />
        <Caja size={[0.4, 0.35, 0.4]} position={[-2.75, 0.68 + rebote(0), 1.3]} color="#B98552" />
        <Caja size={[0.5, 1.2, 0.5]} position={[-0.4, 0.6, 1.4]} color={COLOR.verde} />
      </group>
    </ThreeCanvas>
  );
};
