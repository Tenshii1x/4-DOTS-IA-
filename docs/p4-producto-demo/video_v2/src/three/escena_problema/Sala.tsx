import React from "react";
import { Caja, Comoda, Mesa, Planta, Ropero, Sofa, Silla, Television } from "../modelos";
import { Bloque } from "./Muebles";
import { Sombra } from "./Personajes";
import { PISO_Y } from "./linea";

export const SOFA_SALA = [-1.08, PISO_Y, -1.86] as const;
export const LAMPARA_FOTO = [-2.55, PISO_Y, -1.96] as const;
export const CAJAS_FOTO = [.40, .96, 1.52].flatMap((x) =>
  [0, 1].map((piso): [number, number, number] => [x, PISO_Y + .412 * piso, -1.33]),
);

const Cuadro: React.FC<{ x: number; y: number; ancho: number; color: string }> = ({ x, y, ancho, color }) => (
  <group position={[x, y, -2.507]}>
    <Bloque size={[ancho, .56, .055]} color="#60443C" />
    <Bloque size={[ancho - .07, .49, .014]} pos={[0, 0, .032]} color="#E9D5B1" />
    <Bloque size={[ancho - .18, .35, .013]} pos={[0, 0, .041]} color={color} />
    <Bloque size={[ancho * .58, .095, .01]} pos={[.035, -.074, .05]} rot={[0, 0, .29]} color="#DEA777" />
    <mesh position={[-ancho * .18, .06, .054]}>
      <circleGeometry args={[.069, 24]} />
      <meshBasicMaterial color="#F6D39D" />
    </mesh>
  </group>
);

export const LamparaSala: React.FC<{ position: [number, number, number] }> = ({ position }) => (
  <group position={position}>
    <mesh position={[0, .032, 0]}>
      <cylinderGeometry args={[.18, .2, .064, 20]} />
      <meshStandardMaterial color="#5B4B44" />
    </mesh>
    <Bloque size={[.032, 1.37, .032]} pos={[0, .72, 0]} color="#755C49" />
    <mesh position={[0, 1.48, 0]}>
      <cylinderGeometry args={[.175, .2, .24, 24]} />
      <meshStandardMaterial color="#FFD49D" emissive="#FFA762" emissiveIntensity={.3} />
    </mesh>
  </group>
);

export const Sala: React.FC<{ despues: boolean; foto?: boolean }> = ({ despues, foto = false }) => (
  <group>
    <Bloque size={[7.6, .1, 5.35]} pos={[0, -.004, -.04]} color="#624437" />
    {Array.from({ length: 16 }, (_, i) => (
      <React.Fragment key={i}>
        <Bloque size={[7.55, .008, .324]} pos={[0, .046, -2.52 + i * .334]} color={["#B58362", "#AE7957", "#BC8966", "#B8815D"][i % 4]} />
        <Bloque size={[.012, .004, .321]} pos={[-2.91 + (i % 5) * 1.23, .051, -2.52 + i * .334]} color="#815843" />
      </React.Fragment>
    ))}
    <Bloque size={[3.25, .014, 2.29]} pos={[-.71, .056, .63]} color="#485775" />
    {[-1, 1].map((lado) => (
      <React.Fragment key={lado}>
        <Bloque size={[3.16, .003, .027]} pos={[-.71, .064, .63 + lado * 1.048]} color="#A49583" />
        <Bloque size={[.027, .003, 2.09]} pos={[-.71 + lado * 1.49, .064, .63]} color="#A49583" />
        {Array.from({ length: 26 }, (_, i) =>
          <Bloque key={i} size={[.016, .006, .086]} pos={[-2.23 + i * .119, .055, .63 + lado * 1.173]} color="#B9A08A" />
        )}
      </React.Fragment>
    ))}
    <Bloque size={[7.6, 2.8, .14]} pos={[0, 1.44, -2.66]} color="#EEE5D6" />
    <Bloque size={[.14, 2.8, 5.3]} pos={[-3.73, 1.44, -.02]} color="#C1B1A5" />
    <Bloque size={[7.44, .117, .066]} pos={[0, .109, -2.559]} color="#D9CABA" />
    <Bloque size={[1.73, 1.2, .076]} pos={[-.67, 1.76, -2.55]} color="#766356" />
    <Bloque size={[1.60, 1.07, .017]} pos={[-.67, 1.76, -2.503]} color="#779CAF" />
    {[.28, .53].map((dx, i) =>
      <Bloque key={dx} size={[.096, 1.16, .009]} pos={[-.94 + dx, 1.74, -2.485 + i * .004]} rot={[0, 0, -.57]} color="#A6B9B7" />
    )}
    <Bloque size={[1.77, .07, .14]} pos={[-.67, 1.197, -2.487]} color="#E9DBCA" />
    <Bloque size={[.045, 1.1, .04]} pos={[-.67, 1.765, -2.474]} color="#D7C8B8" />
    <Bloque size={[1.65, .045, .04]} pos={[-.67, 1.76, -2.473]} color="#D7C8B8" />
    <Cuadro x={1.32} y={1.95} ancho={.77} color="#52766F" />
    <Cuadro x={2.1} y={1.74} ancho={.58} color="#A4624D" />
    {!despues && <Sombra x={-1.08} z={-1.83} y={.051} ancho={1.25} fondo={.45} />}
    {!despues && <Sofa position={[...SOFA_SALA]} />}
    {foto ? (
      <>
        <LamparaSala position={[...LAMPARA_FOTO]} />
        {CAJAS_FOTO.map((position) => (
          <Caja key={position.join("/")} position={position} tamano="mediana" etiqueta="mudanza" />
        ))}
      </>
    ) : (
      <>
    <group position={[-3.13, PISO_Y, -.99]} rotation={[0, .35, 0]}><Ropero /></group>
    <Comoda position={[1.77, PISO_Y, -2.135]} />
    {!despues && <Television position={[1.77, PISO_Y + .98, -2.1]} scale={.65} />}
    <Mesa position={[.85, .064, -.22]} scale={.82} rotation={[0, .12, 0]} />
    <Silla position={[1.55, PISO_Y, .1]} rotation={[0, -1.18, 0]} scale={.85} />
    <Planta position={[-2.92, PISO_Y, -2.16]} scale={.85} />
    <LamparaSala position={[3.04, PISO_Y, -2.05]} />
    <pointLight color="#FFB879" position={[3.04, 1.37, -2.01]} distance={3.1} intensity={3.1} />
    {[
      [-2.93, .3, .21], [-2.73, .99, -.28], [2.78, .81, -.15],
      [2.54, 1.5, .28], [3.23, 1.66, -.19], [1.58, 1.71, .24], [-1.63, 1.97, -.18],
    ].slice(despues ? 4 : 0).map(([x, z, giro], i) => (
      <React.Fragment key={x}>
        <Sombra x={x} y={.053} z={z} ancho={.33} fondo={.27} />
        <Caja position={[x, PISO_Y, z]} rotation={[0, giro, 0]} tamano={i % 3 === 0 ? "grande" : "mediana"} etiqueta="mudanza" />
      </React.Fragment>
    ))}
    {!despues && <Caja position={[2.78, PISO_Y + .41, .81]} rotation={[0, .07, 0]} tamano="chica" />}
      </>
    )}
  </group>
);
