import React from "react";
import type { V3 } from "./linea";

export const COL = {
  negro: "#101828",
  piel: "#F2C9A0",
  pelo: "#2A1F1A",
  camisa: "#FF9B5C",
  pantalon: "#2B3E66",
};

export const Bloque: React.FC<{
  readonly size: V3;
  readonly pos?: V3;
  readonly rot?: V3;
  readonly color: string;
}> = ({ size, pos = [0, 0, 0], rot = [0, 0, 0], color }) => (
  <mesh position={pos} rotation={rot}>
    <boxGeometry args={size} />
    <meshStandardMaterial color={color} roughness={.85} />
  </mesh>
);
