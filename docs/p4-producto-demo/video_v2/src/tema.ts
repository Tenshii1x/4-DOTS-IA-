import { loadFont as cargarSpaceGrotesk } from "@remotion/google-fonts/SpaceGrotesk";
import { loadFont as cargarInter } from "@remotion/google-fonts/Inter";

export const COLOR = {
  marino: "#13213C",
  marinoClaro: "#1C2D52",
  marinoProfundo: "#0C1528",
  naranja: "#FF9B5C",
  crema: "#F4F1EA",
  cremaOscuro: "#E6E0D2",
  verde: "#1F7A6B",
  carton: "#C9965F",
  texto2: "rgba(244, 241, 234, 0.72)",
} as const;

export const FUENTE_TITULO = cargarSpaceGrotesk("normal", {
  weights: ["500", "700"],
  subsets: ["latin"],
}).fontFamily;

export const FUENTE_TEXTO = cargarInter("normal", {
  weights: ["400", "500", "600", "700"],
  subsets: ["latin"],
}).fontFamily;

// Margen seguro para 1920×1080.
export const MARGEN_X = 120;
export const MARGEN_Y = 100;

// Frames de fundido entre bloques (la escena siguiente aparece encima).
export const FUNDIDO = 15;

