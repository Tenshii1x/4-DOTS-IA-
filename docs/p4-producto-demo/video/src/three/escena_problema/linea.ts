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
    if (t < v.a[0]) return k === 0 ? 48 : -45;
    if (t < v.a[1]) return mezcla(k === 0 ? 48 : 30, CAMION_Z, salida(seg(t, v.a[0], v.a[1])));
    if (v.s === null || t < v.s[0]) return CAMION_Z;
    if (t < v.s[1]) return mezcla(CAMION_Z, -45, entradaFuerte(seg(t, v.s[0], v.s[1])));
  }
  return CAMION_Z;
};

// Marca de tiempo de cada "Viaje N" (el contador golpea aquí).
export const GOLPES_VIAJE = [4.7, 8.8, 11.8] as const;

// ---- Cámara
type Clave = { t: number; pos: V3; mira: V3; fov: number };
const CLAVES: Clave[] = [
  // Cámara de frente y algo a la izquierda: la sala siempre queda libre y el camión pasa por el carril de la derecha.
  { t: 0, pos: [3.2, 5.8, 12.6], mira: [1.6, 2.0, 0.2], fov: 35 },
  { t: 2.4, pos: [3.5, 5.6, 12.3], mira: [2.0, 2.0, 0.2], fov: 35 },
  { t: 4.8, pos: [3.9, 5.5, 12.4], mira: [2.4, 2.0, 0.2], fov: 35 },
  { t: 7.6, pos: [4.0, 5.4, 12.2], mira: [2.6, 2.0, 0.2], fov: 35 },
  { t: 10.4, pos: [4.2, 5.3, 12.0], mira: [2.8, 2.0, 0.2], fov: 35 },
  { t: 13.3, pos: [4.5, 5.1, 11.6], mira: [3.2, 1.8, 0.2], fov: 36 },
  { t: 14.9, pos: [9.2, 3.5, 6.4], mira: [6.5, 1.0, 0.3], fov: 40 },
  { t: 17.0, pos: [9.6, 4.0, 5.2], mira: [6.5, 0.95, 0.3], fov: 42 },
  { t: 22, pos: [9.2, 4.2, 4.4], mira: [6.4, 0.95, 0.3], fov: 44 },
];

export const camaraEn = (t: number): { pos: V3; mira: V3; fov: number } => {
  let i = 0;
  while (i < CLAVES.length - 2 && t >= CLAVES[i + 1].t) i++;
  const a = CLAVES[i];
  const b = CLAVES[i + 1];
  const p = Easing.inOut(Easing.sin)(seg(t, a.t, b.t));
  return {
    pos: mezcla3(a.pos, b.pos, p),
    mira: mezcla3(a.mira, b.mira, p),
    fov: mezcla(a.fov, b.fov, p),
  };
};

// Marco del camión (x adelante hacia la cabina, y arriba, z lateral) → mundo, con el camión estacionado.
export const camionAMundo = (l: V3): V3 => [CAMION_X + l[2], l[1], CAMION_Z - l[0]];
export const mundoACamion = (w: V3): V3 => [-(w[2] - CAMION_Z), w[1], w[0] - CAMION_X];
