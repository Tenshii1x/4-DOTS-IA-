import { Easing, interpolate } from "remotion";

// Línea de tiempo de la escena PROBLEMA, en segundos (0–22). Todo depende de `t`.
export type V3 = [number, number, number];

export const DURACION_BASE = 22;
export const PISO_Y = 0.05; // cara superior del piso de la sala
export const CAMION_X = 5.3;
export const CAMION_Z = -0.3; // donde se estaciona
export const GIRO_CAMION = Math.PI / 2; // cabina hacia -Z, puerta trasera hacia la cámara (+Z)
export const ESCALA_CAMION = 0.7;
export const ESCALA_FURGON = 0.9; // camión "chico" (el de Piezas mide 4.4 m)
export const PISO_FURGON = 0.62 * ESCALA_FURGON + 0.025; // cara superior del piso del furgón

export const seg = (t: number, a: number, b: number, easing?: (n: number) => number): number =>
  interpolate(t, [a, b], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing,
  });

export const suave = Easing.bezier(0.45, 0, 0.2, 1);
export const salida = Easing.bezier(0.16, 1, 0.3, 1);
export const entradaFuerte = Easing.bezier(0.6, 0, 0.9, 0.5);

export const mezcla = (a: number, b: number, p: number): number => a + (b - a) * p;
export const mezcla3 = (a: V3, b: V3, p: number): V3 => [
  mezcla(a[0], b[0], p),
  mezcla(a[1], b[1], p),
  mezcla(a[2], b[2], p),
];

// ---- Camión: tres viajes. a = llegada, s = salida.
export const VIAJES = [
  { a: [2.3, 4.6], s: [7.6, 8.6] },
  { a: [8.7, 9.5], s: [10.8, 11.6] },
  { a: [11.7, 12.4], s: null },
] as const;

export const camionZ = (t: number): number => {
  for (let k = 0; k < VIAJES.length; k++) {
    const v = VIAJES[k];
    if (t < v.a[0]) return -45;
    if (t < v.a[1]) return mezcla(-45, CAMION_Z, salida(seg(t, v.a[0], v.a[1])));
    if (v.s === null || t < v.s[0]) return CAMION_Z;
    if (t < v.s[1]) return mezcla(CAMION_Z, -45, entradaFuerte(seg(t, v.s[0], v.s[1])));
  }
  return CAMION_Z;
};

// Marca de tiempo de cada "Viaje N" (el contador golpea aquí).
export const GOLPES_VIAJE = [4.55, 8.85, 11.85] as const;

// ---- Cámara
type Plano = { desde: number; hasta: number; pos: V3; fin: V3; mira: V3; fov: number };
const PLANOS: Plano[] = [
  { desde: 0, hasta: 3.65, pos: [1.6, 2.5, 7.9], fin: [1.3, 2.35, 7.45], mira: [0, 1.05, .3], fov: 44 },
  { desde: 3.65, hasta: 13.6, pos: [7.2, 4.55, 9.3], fin: [7.3, 4.8, 8.5], mira: [1.65, .85, .32], fov: 38 },
  { desde: 13.6, hasta: 16.75, pos: [9.5, 3.85, 4.45], fin: [9.1, 3.6, 4.1], mira: [4.65, 1.0, .69], fov: 47 },
  { desde: 16.75, hasta: 22, pos: [.5, 1.86, 4.95], fin: [.4, 1.82, 4.65], mira: [0, 1.17, 1.16], fov: 42 },
];

export const CORTES_PROBLEMA = PLANOS.slice(1).map((plano) => plano.desde);

export const camaraEn = (t: number): { pos: V3; mira: V3; fov: number } => {
  const plano = PLANOS.find((p) => t < p.hasta) ?? PLANOS[PLANOS.length - 1];
  return {
    pos: mezcla3(plano.pos, plano.fin, seg(t, plano.desde, plano.hasta, Easing.inOut(Easing.sin))),
    mira: plano.mira,
    fov: plano.fov,
  };
};

// Marco del camión (x adelante hacia la cabina, y arriba, z lateral) → mundo, con el camión estacionado.
export const camionAMundo = (l: V3): V3 => [CAMION_X + l[2], l[1], CAMION_Z - l[0]];
export const mundoACamion = (w: V3): V3 => [-(w[2] - CAMION_Z), w[1], w[0] - CAMION_X];
