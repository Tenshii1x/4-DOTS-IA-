import { Easing, interpolate } from "remotion";
import { PROBLEMA as S } from "../../contenido/sincronia";

export type V3 = [number, number, number];
export const PISO_Y = .05;
export const PISO_FURGON = .583;
export const CAMION_X = 5.65;
export const TRASERA = 1.845;

export const suave = Easing.inOut(Easing.sin);
export const seg = (t: number, a: number, b: number, easing = Easing.linear) =>
  interpolate(t, [a, b], [0, 1], { easing, extrapolateLeft: "clamp", extrapolateRight: "clamp" });

export const mezcla = (a: number, b: number, p: number) => a + (b - a) * p;
const mezcla3 = (a: V3, b: V3, p: number): V3 =>
  [mezcla(a[0], b[0], p), mezcla(a[1], b[1], p), mezcla(a[2], b[2], p)];

export const CORTES = {
  lucia: 2.2, llegada: 3.55, sofa: 5.15, caja: 7.12, caida: 9.22,
  partida: 10.4, regreso: 12.1, tercero: 13.8, ajuste: 14.98, reloj: 15.35, interior: 19,
};

// Editamos las acciones con las pausas de la locución y dejamos respirar el plano final.
export const tiempoDelPlano = (t: number, fin: number) => {
  if (t >= S.huecosPlano && t < S.tresViajes) {
    return mezcla(CORTES.interior, 22, seg(t, S.huecosPlano, S.tresViajes));
  }
  return interpolate(
    t,
    [0, S.unaSalida, S.llegaCamion, S.sofaNoPasa, S.cajas, S.caeCaja, S.viajeUno, S.viajeDos,
      S.huecosPlano, S.tresViajes, S.acomodo, S.reloj, S.levantaCelular, fin],
    [0, CORTES.lucia, CORTES.llegada, CORTES.sofa, CORTES.caja, CORTES.caida, CORTES.partida,
      CORTES.regreso, 13.45, CORTES.tercero, CORTES.ajuste, CORTES.reloj, 17.5, 18.99],
  );
};

type Plano = { desde: number; pos: V3; fin: V3; mira: V3; fov: number };
const PLANOS: Plano[] = [
  { desde: 0, pos: [3.65, 2.62, 6.2], fin: [3.0, 2.35, 5.55], mira: [-.22, 1.02, -.62], fov: 48 },
  { desde: CORTES.lucia, pos: [.42, 1.65, 3.55], fin: [.27, 1.61, 3.29], mira: [-.57, 1.31, .76], fov: 40 },
  { desde: CORTES.llegada, pos: [10.3, 2.7, -4.85], fin: [9.9, 2.45, -4.63], mira: [5.36, 1.07, -.43], fov: 46 },
  { desde: CORTES.sofa, pos: [7.95, 1.86, 5.65], fin: [7.64, 1.76, 5.38], mira: [5.54, 1.05, 1.72], fov: 41 },
  { desde: CORTES.caja, pos: [8.23, 1.61, 4.3], fin: [8.02, 1.48, 4.05], mira: [5.91, .93, 1.95], fov: 47 },
  { desde: CORTES.caida, pos: [4.02, .91, 2.52], fin: [4.05, .85, 2.56], mira: [5.56, .46, 2.13], fov: 55 },
  { desde: CORTES.partida, pos: [9.2, 2.57, 5.67], fin: [9.03, 2.47, 5.43], mira: [4.75, .94, -.8], fov: 47 },
  { desde: CORTES.regreso, pos: [9.2, 2.48, -4.68], fin: [9.03, 2.38, -4.5], mira: [5.47, .94, -.37], fov: 43 },
  { desde: CORTES.tercero, pos: [9.2, 2.48, -4.68], fin: [9.03, 2.38, -4.5], mira: [5.47, .94, -.37], fov: 43 },
  { desde: CORTES.ajuste, pos: [7.83, 2.08, 4.37], fin: [7.53, 1.82, 4.19], mira: [5.74, .96, 1.65], fov: 40 },
  { desde: CORTES.reloj, pos: [.64, 1.56, 2.98], fin: [.47, 1.51, 2.75], mira: [.04, 1.25, .8], fov: 43 },
  { desde: CORTES.interior, pos: [5.72, 1.31, 2.24], fin: [5.67, 1.28, 1.81], mira: [5.62, 1.30, -.45], fov: 66 },
];

export const camaraEn = (t: number) => {
  const siguiente = PLANOS.findIndex((plano) => t < plano.desde);
  const i = siguiente < 0 ? PLANOS.length - 1 : siguiente - 1;
  const plano = PLANOS[i];
  return {
    pos: mezcla3(plano.pos, plano.fin, seg(t, plano.desde, PLANOS[i + 1]?.desde ?? 22, suave)),
    mira: plano.mira,
    fov: plano.fov,
  };
};

export const camionZ = (t: number) => {
  if (t < CORTES.sofa) return mezcla(-5.8, 0, seg(t, CORTES.llegada, 5.01, Easing.out(Easing.cubic)));
  if (t < CORTES.regreso) return mezcla(0, -5, seg(t, 10.52, 12.08, Easing.in(Easing.quad)));
  if (t < CORTES.tercero) {
    return mezcla(-5.4, 0, seg(t, CORTES.regreso, 13.03, Easing.out(Easing.quad)))
      - 6.4 * seg(t, 13.33, CORTES.tercero, Easing.in(Easing.quad));
  }
  return mezcla(-5.4, 0, seg(t, CORTES.tercero, 14.89, Easing.out(Easing.quad)));
};
