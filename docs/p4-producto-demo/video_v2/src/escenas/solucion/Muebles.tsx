import React from "react";
import { Caja, Sofa } from "../../three/modelos";
import { LamparaSala } from "../../three/escena_problema/Sala";

// Despacha a los modelos detallados de src/three/modelos (origen = centro de la base, frente hacia +z).
export type Tipo = "sofa" | "lampara" | "caja";

// Huella real [ancho(x), alto(y), fondo(z)] de cada modelo (de MEDIDAS) sin girar.
export const MEDIDA: Record<Tipo, [number, number, number]> = {
  sofa: [2.30, 1.03, 0.98],
  lampara: [0.4, 1.6, 0.4],
  caja: [0.5, 0.412, 0.429],
};

export const Mueble: React.FC<{ readonly tipo: Tipo }> = ({ tipo }) => {
  switch (tipo) {
    case "sofa":
      return <Sofa />;
    case "lampara":
      return <LamparaSala position={[0, 0, 0]} />;
    case "caja":
      return <Caja tamano="mediana" />;
  }
};

