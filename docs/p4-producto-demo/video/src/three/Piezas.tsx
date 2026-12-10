import React from "react";
import { COLOR } from "../tema";

type V3 = [number, number, number];

// Caja de color con sombreado plano (estilo low-poly).
export const Caja: React.FC<{
  readonly size: V3;
  readonly position?: V3;
  readonly rotation?: V3;
  readonly color: string;
}> = ({ size, position = [0, 0, 0], rotation = [0, 0, 0], color }) => (
  <mesh position={position} rotation={rotation}>
    <boxGeometry args={size} />
    <meshStandardMaterial color={color} flatShading roughness={0.85} />
  </mesh>
);

const Rueda: React.FC<{ readonly position: V3 }> = ({ position }) => (
  <group position={position}>
    <mesh rotation={[Math.PI / 2, 0, 0]}>
      <cylinderGeometry args={[0.36, 0.36, 0.28, 10]} />
      <meshStandardMaterial color="#0B1222" flatShading roughness={0.9} />
    </mesh>
    <mesh rotation={[Math.PI / 2, 0, 0]}>
      <cylinderGeometry args={[0.16, 0.16, 0.3, 8]} />
      <meshStandardMaterial color="#9AA3B5" flatShading />
    </mesh>
  </group>
);

// Camión hecho con cajas. Mide ~4.4 de largo (eje X); la parte trasera mira a -X.
// Si `abierto`, el furgón no tiene puerta trasera para ver la carga entrar.
export const Camion: React.FC<{
  readonly position?: V3;
  readonly rotation?: V3;
  readonly abierto?: boolean;
}> = ({ position = [0, 0, 0], rotation = [0, 0, 0], abierto = false }) => {
  const furgonLargo = 3;
  const furgonAlto = 1.7;
  const furgonAncho = 1.6;
  const pared = 0.06;
  const baseY = 0.62;
  const cx = -0.55; // centro del furgón
  return (
    <group position={position} rotation={rotation}>
      {/* chasis */}
      <Caja size={[4.4, 0.22, 1.3]} position={[0, 0.42, 0]} color="#26324D" />
      {/* furgón */}
      {abierto ? (
        <group position={[cx, baseY + furgonAlto / 2, 0]}>
          <Caja size={[furgonLargo, pared, furgonAncho]} position={[0, -furgonAlto / 2, 0]} color={COLOR.cremaOscuro} />
          <Caja size={[furgonLargo, furgonAlto, pared]} position={[0, 0, furgonAncho / 2]} color={COLOR.crema} />
          <Caja size={[furgonLargo, furgonAlto, pared]} position={[0, 0, -furgonAncho / 2]} color={COLOR.crema} />
          <Caja size={[pared, furgonAlto, furgonAncho]} position={[furgonLargo / 2, 0, 0]} color={COLOR.cremaOscuro} />
          {/* franja naranja */}
          <Caja size={[furgonLargo + 0.02, 0.16, furgonAncho + 0.02]} position={[0, -0.45, 0]} color={COLOR.naranja} />
        </group>
      ) : (
        <group position={[cx, baseY + furgonAlto / 2, 0]}>
          <Caja size={[furgonLargo, furgonAlto, furgonAncho]} color={COLOR.crema} />
          <Caja size={[furgonLargo + 0.02, 0.16, furgonAncho + 0.02]} position={[0, -0.45, 0]} color={COLOR.naranja} />
        </group>
      )}
      {/* cabina */}
      <Caja size={[1.15, 1.25, 1.5]} position={[1.55, baseY + 0.62, 0]} color={COLOR.naranja} />
      <Caja size={[0.5, 0.5, 1.52]} position={[1.9, baseY + 0.95, 0]} color="#2B3E66" />
      <Caja size={[0.08, 0.18, 1.2]} position={[2.13, baseY + 0.2, 0]} color="#FFD9A8" />
      {/* ruedas */}
      <Rueda position={[1.45, 0.36, 0.68]} />
      <Rueda position={[1.45, 0.36, -0.68]} />
      <Rueda position={[-1.3, 0.36, 0.68]} />
      <Rueda position={[-1.3, 0.36, -0.68]} />
      <Rueda position={[-0.5, 0.36, 0.68]} />
      <Rueda position={[-0.5, 0.36, -0.68]} />
    </group>
  );
};

// Casa low-poly: cuerpo, techo de 4 aguas, puerta y ventanas.
export const Casa: React.FC<{ readonly position?: V3; readonly rotation?: V3 }> = ({
  position = [0, 0, 0],
  rotation = [0, 0, 0],
}) => (
  <group position={position} rotation={rotation}>
    <Caja size={[2.6, 1.8, 2.2]} position={[0, 0.9, 0]} color={COLOR.crema} />
    <mesh position={[0, 2.35, 0]} rotation={[0, Math.PI / 4, 0]}>
      <coneGeometry args={[2.1, 1.1, 4]} />
      <meshStandardMaterial color={COLOR.naranja} flatShading roughness={0.8} />
    </mesh>
    {/* puerta (cara +Z) */}
    <Caja size={[0.55, 1, 0.06]} position={[0.55, 0.5, 1.11]} color={COLOR.verde} />
    {/* ventanas */}
    <Caja size={[0.6, 0.5, 0.06]} position={[-0.55, 1.15, 1.11]} color="#2B3E66" />
    <Caja size={[0.06, 0.5, 0.6]} position={[1.31, 1.15, -0.4]} color="#2B3E66" />
    <Caja size={[0.06, 0.5, 0.6]} position={[1.31, 1.15, 0.5]} color="#2B3E66" />
    {/* chimenea */}
    <Caja size={[0.3, 0.6, 0.3]} position={[-0.7, 2.7, -0.5]} color={COLOR.cremaOscuro} />
  </group>
);

// Suelo: una losa baja que da contexto a la escena.
export const Suelo: React.FC<{ readonly size?: number; readonly color?: string }> = ({
  size = 9,
  color = COLOR.marinoClaro,
}) => (
  <mesh position={[0, -0.06, 0]}>
    <boxGeometry args={[size, 0.12, size]} />
    <meshStandardMaterial color={color} flatShading roughness={1} />
  </mesh>
);

export const Luces: React.FC = () => (
  <>
    <ambientLight intensity={0.85} />
    <hemisphereLight args={["#FFF4E6", "#13203B", 0.8]} />
    <directionalLight position={[6, 10, 5]} intensity={1.9} />
    <directionalLight position={[-6, 4, -3]} intensity={0.45} color="#9DB7FF" />
  </>
);
