import React from "react";
import { Bloque } from "./Muebles";
import { ESCALA_FURGON, type V3 } from "./linea";

// Camión chico con corte: sin la pared del lado de la cámara (+Z local) y sin puerta trasera,
// para ver la carga. Misma geometría que Piezas.Camion; ya viene a escala ESCALA_FURGON (metros reales).
const Rueda: React.FC<{ readonly pos: V3 }> = ({ pos }) => (
  <group position={pos}>
    <mesh rotation={[Math.PI / 2, 0, 0]}>
      <cylinderGeometry args={[0.25, 0.25, 0.2, 10]} />
      <meshStandardMaterial color="#0B1222" flatShading roughness={0.9} />
    </mesh>
    <mesh rotation={[Math.PI / 2, 0, 0]}>
      <cylinderGeometry args={[0.11, 0.11, 0.21, 8]} />
      <meshStandardMaterial color="#9AA3B5" flatShading />
    </mesh>
  </group>
);

export const CamionCorte: React.FC = () => {
  const s = ESCALA_FURGON;
  const cx = -0.55 * s;
  const largo = 3 * s;
  const alto = 1.7 * s;
  const ancho = 1.6 * s;
  const base = 0.62 * s;
  const p = 0.05;
  return (
    <group>
      <Bloque size={[4.4 * s, 0.22 * s, 1.3 * s]} pos={[0, 0.42 * s, 0]} color="#26324D" />
      <group position={[cx, base + alto / 2, 0]}>
        <Bloque size={[largo, p, ancho]} pos={[0, -alto / 2, 0]} color="#E6E0D2" />
        {/* pared lejana (lado sala) */}
        <Bloque size={[largo, alto, p]} pos={[0, 0, -ancho / 2]} color="#F4F1EA" />
        {/* barandilla baja del lado de la cámara */}
        <Bloque size={[largo, 0.09, p]} pos={[0, -alto / 2 + 0.05, ancho / 2]} color="#F4F1EA" />
        {/* pared delantera (hacia la cabina) */}
        <Bloque size={[p, alto, ancho]} pos={[largo / 2, 0, 0]} color="#E6E0D2" />
        <Bloque size={[largo + 0.02, 0.13, 0.02]} pos={[0, -alto / 2 + 0.3, -ancho / 2 - 0.02]} color="#FF9B5C" />
        <Bloque size={[0.02, 0.13, ancho]} pos={[largo / 2 + 0.02, -alto / 2 + 0.3, 0]} color="#FF9B5C" />
      </group>
      <Bloque size={[1.15 * s, 1.25 * s, 1.5 * s]} pos={[1.55 * s, base + 0.62 * s, 0]} color="#FF9B5C" />
      <Bloque size={[0.5 * s, 0.5 * s, 1.52 * s]} pos={[1.9 * s, base + 0.95 * s, 0]} color="#2B3E66" />
      <Bloque size={[0.08 * s, 0.18 * s, 1.2 * s]} pos={[2.13 * s, base + 0.2 * s, 0]} color="#FFD9A8" />
      {[1.45, -0.5, -1.3].map((x) => (
        <React.Fragment key={x}>
          <Rueda pos={[x * s, 0.36 * s, 0.68 * s]} />
          <Rueda pos={[x * s, 0.36 * s, -0.68 * s]} />
        </React.Fragment>
      ))}
    </group>
  );
};
