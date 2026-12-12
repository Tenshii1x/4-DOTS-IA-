import { ThreeCanvas } from "@remotion/three";
import { useThree } from "@react-three/fiber";
import React, { useLayoutEffect } from "react";
import type { PerspectiveCamera } from "three";
import { camaraEn } from "./linea";
import { Mundo } from "./Mundo";

// La cámara se mueve solo con `t` (segundos de la escena): nada de useFrame.
const Camara: React.FC<{ readonly t: number }> = ({ t }) => {
  const camera = useThree((s) => s.camera) as PerspectiveCamera;
  const c = camaraEn(t);
  useLayoutEffect(() => {
    camera.position.set(...c.pos);
    camera.lookAt(...c.mira);
    camera.fov = c.fov;
    camera.near = 0.05;
    camera.far = 120;
    camera.updateProjectionMatrix();
    camera.updateMatrixWorld();
  });
  return null;
};

export const Escena3D: React.FC<{ readonly t: number; readonly width: number; readonly height: number; readonly huecos: boolean; readonly celular: number }> = ({
  t,
  width,
  height,
  huecos,
  celular,
}) => (
  <ThreeCanvas width={width} height={height} camera={{ position: [9, 5.8, 10.8], fov: 38, near: 0.05, far: 120 }}>
    <Camara t={t} />
    <Mundo t={t} huecos={huecos} celular={celular} />
  </ThreeCanvas>
);
