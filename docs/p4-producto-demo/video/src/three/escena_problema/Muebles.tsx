import React from "react";
import { type V3 } from "./linea";

// Muebles y figura hechos con cajas (respaldo mientras no estén los modelos detallados).
// Convención: el origen de cada pieza es el CENTRO de su caja envolvente.
export const COL = {
  carton: "#C9965F",
  cartonOscuro: "#A9773F",
  cinta: "#E8D3A8",
  verdeSofa: "#2A9D84",
  verdeSofaClaro: "#34B898",
  madera: "#7A5236",
  maderaClara: "#9C6B45",
  negro: "#101828",
  pantalla: "#243B63",
  piel: "#F2C9A0",
  pelo: "#2A1F1A",
  camisa: "#FF9B5C",
  pantalon: "#2B3E66",
  hoja: "#2EE6A6",
  maceta: "#B5653A",
  pared: "#F4F1EA",
  paredSombra: "#E6E0D2",
  piso: "#E3D5BC",
  alfombra: "#4A5F94",
};

export const Bloque: React.FC<{
  readonly size: V3;
  readonly pos?: V3;
  readonly rot?: V3;
  readonly color: string;
}> = ({ size, pos = [0, 0, 0], rot = [0, 0, 0], color }) => (
  <mesh position={pos} rotation={rot}>
    <boxGeometry args={size} />
    <meshStandardMaterial color={color} flatShading roughness={0.85} />
  </mesh>
);

export const CajaCarton: React.FC<{ readonly size: V3 }> = ({ size }) => (
  <group>
    <Bloque size={size} color={COL.carton} />
    {/* cinta */}
    <Bloque size={[size[0] * 0.2, size[1] + 0.012, size[2] + 0.012]} color={COL.cinta} />
    <Bloque size={[size[0] * 0.8, 0.006, size[2] * 0.25]} pos={[0, size[1] / 2 + 0.004, 0]} color={COL.cartonOscuro} />
  </group>
);

export const SofaP: React.FC<{ readonly size: V3 }> = ({ size }) => {
  const [w, h, d] = size;
  return (
    <group>
      <Bloque size={[w, h * 0.5, d]} pos={[0, -h * 0.25, 0]} color={COL.verdeSofa} />
      <Bloque size={[w, h * 0.52, d * 0.26]} pos={[0, h * 0.0, -d * 0.37]} color={COL.verdeSofa} />
      <Bloque size={[w * 0.12, h * 0.42, d]} pos={[-w * 0.44, -h * 0.02, 0]} color={COL.verdeSofa} />
      <Bloque size={[w * 0.12, h * 0.42, d]} pos={[w * 0.44, -h * 0.02, 0]} color={COL.verdeSofa} />
      <Bloque size={[w * 0.34, h * 0.14, d * 0.62]} pos={[-w * 0.19, h * 0.02, d * 0.08]} color={COL.verdeSofaClaro} />
      <Bloque size={[w * 0.34, h * 0.14, d * 0.62]} pos={[w * 0.19, h * 0.02, d * 0.08]} color={COL.verdeSofaClaro} />
    </group>
  );
};

export const RoperoP: React.FC<{ readonly size: V3 }> = ({ size }) => {
  const [w, h, d] = size;
  return (
    <group>
      <Bloque size={size} color={COL.madera} />
      <Bloque size={[0.012, h * 0.9, 0.01]} pos={[0, 0, d / 2 + 0.004]} color={COL.negro} />
      <Bloque size={[0.03, 0.18, 0.03]} pos={[-w * 0.12, 0, d / 2 + 0.02]} color={COL.cinta} />
      <Bloque size={[0.03, 0.18, 0.03]} pos={[w * 0.12, 0, d / 2 + 0.02]} color={COL.cinta} />
    </group>
  );
};

export const MesaP: React.FC<{ readonly size: V3 }> = ({ size }) => {
  const [w, h, d] = size;
  const lx = w / 2 - 0.05;
  const lz = d / 2 - 0.05;
  return (
    <group>
      <Bloque size={[w, 0.06, d]} pos={[0, h / 2 - 0.03, 0]} color={COL.maderaClara} />
      {[[-lx, -lz], [lx, -lz], [-lx, lz], [lx, lz]].map(([x, z]) => (
        <Bloque key={`${x}${z}`} size={[0.06, h - 0.06, 0.06]} pos={[x, -0.03, z]} color={COL.madera} />
      ))}
    </group>
  );
};

export const TeleP: React.FC<{ readonly size: V3 }> = ({ size }) => (
  <group>
    <Bloque size={size} color={COL.negro} />
    <Bloque size={[size[0] * 0.92, size[1] * 0.86, 0.01]} pos={[0, 0, size[2] / 2 + 0.003]} color={COL.pantalla} />
  </group>
);

export const PlantaP: React.FC = () => (
  <group>
    <mesh position={[0, 0.2, 0]}>
      <cylinderGeometry args={[0.2, 0.15, 0.4, 8]} />
      <meshStandardMaterial color={COL.maceta} flatShading />
    </mesh>
    <mesh position={[0, 0.75, 0]}>
      <coneGeometry args={[0.38, 0.9, 7]} />
      <meshStandardMaterial color={COL.hoja} flatShading />
    </mesh>
    <mesh position={[0.12, 1.05, 0.05]} rotation={[0, 0, -0.2]}>
      <coneGeometry args={[0.22, 0.6, 6]} />
      <meshStandardMaterial color="#1FBF8A" flatShading />
    </mesh>
  </group>
);

export const LamparaP: React.FC = () => (
  <group>
    <mesh position={[0, 0.03, 0]}>
      <cylinderGeometry args={[0.16, 0.18, 0.06, 10]} />
      <meshStandardMaterial color={COL.negro} flatShading />
    </mesh>
    <Bloque size={[0.04, 1.35, 0.04]} pos={[0, 0.7, 0]} color={COL.negro} />
    <mesh position={[0, 1.5, 0]}>
      <cylinderGeometry args={[0.2, 0.3, 0.32, 10]} />
      <meshStandardMaterial color="#FFE2B8" flatShading emissive="#FFC98A" emissiveIntensity={0.35} />
    </mesh>
  </group>
);

// Persona preocupada: una mano en la cabeza, la cabeza que niega y el cuerpo que se mece.
export const PersonaP: React.FC<{ readonly t: number }> = ({ t }) => {
  const mece = Math.sin(t * 2.4) * 0.05;
  const niega = Math.sin(t * 3.2) * 0.22;
  const mano = 2.3 + Math.sin(t * 4.1) * 0.07;
  return (
    <group rotation={[0, 0, mece * 0.4]}>
      <Bloque size={[0.15, 0.72, 0.17]} pos={[-0.1, 0.36, 0]} color={COL.pantalon} />
      <Bloque size={[0.15, 0.72, 0.17]} pos={[0.1, 0.36, 0]} color={COL.pantalon} />
      <Bloque size={[0.46, 0.58, 0.26]} pos={[0, 1.0, 0]} color={COL.camisa} />
      {/* brazo derecho cae, el izquierdo sube a la cabeza */}
      <Bloque size={[0.12, 0.55, 0.13]} pos={[0.3, 0.98, 0]} rot={[0, 0, 0.1]} color={COL.camisa} />
      <group position={[-0.29, 1.24, 0]} rotation={[0, 0, mano]}>
        <Bloque size={[0.12, 0.55, 0.13]} pos={[0, -0.26, 0]} color={COL.camisa} />
        <Bloque size={[0.12, 0.12, 0.13]} pos={[0, -0.55, 0]} color={COL.piel} />
      </group>
      <group position={[0, 1.5, 0]} rotation={[0, niega, 0]}>
        <mesh>
          <sphereGeometry args={[0.17, 12, 10]} />
          <meshStandardMaterial color={COL.piel} flatShading />
        </mesh>
        <mesh position={[0, 0.06, -0.02]}>
          <sphereGeometry args={[0.18, 12, 8, 0, Math.PI * 2, 0, Math.PI * 0.52]} />
          <meshStandardMaterial color={COL.pelo} flatShading />
        </mesh>
        <Bloque size={[0.05, 0.012, 0.02]} pos={[-0.06, 0.05, 0.16]} rot={[0, 0, 0.35]} color={COL.pelo} />
        <Bloque size={[0.05, 0.012, 0.02]} pos={[0.06, 0.05, 0.16]} rot={[0, 0, -0.35]} color={COL.pelo} />
        <Bloque size={[0.03, 0.03, 0.02]} pos={[-0.06, 0.0, 0.16]} color={COL.negro} />
        <Bloque size={[0.03, 0.03, 0.02]} pos={[0.06, 0.0, 0.16]} color={COL.negro} />
        <Bloque size={[0.07, 0.015, 0.02]} pos={[0, -0.08, 0.165]} color={COL.negro} />
      </group>
    </group>
  );
};
