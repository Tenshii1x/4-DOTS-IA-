import React from "react";
import { Caja, Escritorio, Refrigeradora, Ropero, Silla, Sofa, Television } from "../../three/modelos";

// Despacha a los modelos detallados de src/three/modelos (origen = centro de la base, frente hacia +z).
export type Tipo = "sofa" | "refri" | "ropero" | "tele" | "escritorio" | "silla" | "caja" | "cajaGrande";

// Huella real [ancho(x), alto(y), fondo(z)] de cada modelo (de MEDIDAS) sin girar.
export const MEDIDA: Record<Tipo, [number, number, number]> = {
  sofa: [2.30, 1.03, 0.98],
  refri: [0.7, 1.8, 0.84],
  ropero: [1.36, 1.99, 0.84],
  tele: [1.2, 1.2, 0.38],
  escritorio: [1.35, 1.14, 0.68],
  silla: [0.48, 1.16, 0.58],
  caja: [0.5, 0.412, 0.429],
  cajaGrande: [0.7, 0.562, 0.579],
};

export const Mueble: React.FC<{ readonly tipo: Tipo }> = ({ tipo }) => {
  switch (tipo) {
    case "sofa":
      return <Sofa />;
    case "refri":
      return <Refrigeradora />;
    case "ropero":
      return <Ropero />;
    case "tele":
      return <Television />;
    case "escritorio":
      return <Escritorio />;
    case "silla":
      return <Silla />;
    case "caja":
      return <Caja tamano="mediana" />;
    default:
      return <Caja tamano="grande" />;
  }
};

