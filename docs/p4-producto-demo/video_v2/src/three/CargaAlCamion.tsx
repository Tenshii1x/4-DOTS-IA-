import { ThreeCanvas } from "@remotion/three";
import React from "react";
import { Easing, interpolate, useCurrentFrame, useVideoConfig } from "remotion";
import { COLOR } from "../tema";
import { Camion, Luces, Suelo } from "./Piezas";

type V3 = [number, number, number];

type Objeto = {
  size: V3;
  color: string;
  desde: V3;
  hasta: V3; // posición final dentro del furgón (coordenadas del mundo)
};

// El camión está en el origen; el furgón abierto ocupa x ∈ [-2.05, 0.95].
const OBJETOS: Objeto[] = [
  { size: [0.7, 1.35, 0.6], color: "#DCE3EE", desde: [-5, 0.7, 2.4], hasta: [0.55, 1.33, -0.4] }, // refrigeradora
  { size: [0.9, 1.4, 0.5], color: COLOR.verde, desde: [-5.5, 0.7, -2.2], hasta: [0.55, 1.36, 0.38] }, // ropero
  { size: [1.3, 0.5, 0.65], color: "#4E6A9E", desde: [-4.2, 0.25, 3.2], hasta: [-0.55, 0.91, -0.35] }, // sofá
  { size: [0.55, 0.5, 0.55], color: COLOR.carton, desde: [-3.6, 0.25, -3.2], hasta: [-0.6, 0.91, 0.4] },
  { size: [0.5, 0.45, 0.5], color: "#B98552", desde: [-4.6, 0.22, 0.4], hasta: [-1.25, 0.89, 0.35] },
  { size: [0.45, 0.4, 0.45], color: COLOR.carton, desde: [-3.2, 0.2, 1.6], hasta: [-1.3, 0.86, -0.3] },
];

export const CargaAlCamion: React.FC<{ readonly width: number; readonly height: number }> = ({
  width,
  height,
}) => {
  const frame = useCurrentFrame();
  const { durationInFrames } = useVideoConfig();
  const giro = interpolate(frame, [0, durationInFrames], [0.55, 0.25]);
  const inicio = Math.round(durationInFrames * 0.12);
  const paso = Math.round(durationInFrames * 0.11);
  const vuelo = 34;

  return (
    <ThreeCanvas
      width={width}
      height={height}
      orthographic
      camera={{ position: [-10, 7.5, 9], zoom: 96, near: 0.1, far: 100 }}
    >
      <Luces />
      <group rotation={[0, giro, 0]} position={[0.3, -1.2, 0]}>
        <Suelo size={6.4} color="#D9D1BF" />
        <Camion abierto />
        {OBJETOS.map((o, i) => {
          const t = interpolate(frame, [inicio + i * paso, inicio + i * paso + vuelo], [0, 1], {
            extrapolateLeft: "clamp",
            extrapolateRight: "clamp",
            easing: Easing.bezier(0.45, 0, 0.2, 1),
          });
          const arco = Math.sin(t * Math.PI) * 2.4;
          const pos: V3 = [
            o.desde[0] + (o.hasta[0] - o.desde[0]) * t,
            o.desde[1] + (o.hasta[1] - o.desde[1]) * t + arco,
            o.desde[2] + (o.hasta[2] - o.desde[2]) * t,
          ];
          return (
            <mesh key={i} position={pos} rotation={[0, (1 - t) * 1.2, (1 - t) * 0.5]}>
              <boxGeometry args={o.size} />
              <meshStandardMaterial color={o.color} flatShading roughness={0.85} />
            </mesh>
          );
        })}
      </group>
    </ThreeCanvas>
  );
};
