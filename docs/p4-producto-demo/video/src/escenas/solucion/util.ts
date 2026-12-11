import { Easing, interpolate } from "remotion";

// Interpola por SEGUNDOS (s) con límites y una curva suave.
export const ip = (
  s: number,
  rango: [number, number],
  valores: [number, number],
  easing: (t: number) => number = Easing.bezier(0.33, 1, 0.68, 1),
) =>
  interpolate(s, rango, valores, {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing,
  });

// Pulso 0→1→0 entre a y b.
export const pulso = (s: number, a: number, b: number) =>
  interpolate(s, [a, (a + b) / 2, b], [0, 1, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });

export const REBOTE = Easing.bezier(0.34, 1.56, 0.64, 1);
