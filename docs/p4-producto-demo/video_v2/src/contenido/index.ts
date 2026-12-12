import { getStaticFiles } from "remotion";
import datos from "./rotulos.json";
import lista from "./archivos.json";

// ---- Esquema del archivo de contenido (el mismo de docs/p4-producto-demo/textos/rotulos.json)
export type IdBloque = "problema" | "solucion" | "recorrido" | "impacto" | "cierre";

export type Producto = { nombre: string; quien_paga: string };

export type Bloque = {
  id: IdBloque;
  inicio_s: number;
  fin_s: number;
  titulo: string;
  subtitulo?: string;
  pasos?: string[];
  productos?: Producto[];
  equipo?: string;
};

export type Rotulo = {
  etiqueta?: string;
  inicio_s: number;
  fin_s: number;
  texto: string;
  tipo: "decision" | "paso";
};

export type SubtituloVoz = { inicio_s: number; fin_s: number; texto: string };

export type Contenido = {
  version: number;
  duracion_total_s: number;
  frase_pitch: string;
  bloques: Bloque[];
  rotulos_recorrido: Rotulo[];
  subtitulos_voz: SubtituloVoz[];
};

export const contenido = datos as Contenido;

// Duración máxima permitida por el concurso: 2:00.
export const FPS = 30;
export const MAX_FRAMES = 120 * FPS;

export const duracionTotalFrames = (): number =>
  Math.min(MAX_FRAMES, Math.max(1, Math.round(contenido.duracion_total_s * FPS)));

export const bloque = (id: IdBloque): Bloque => {
  const b = contenido.bloques.find((x) => x.id === id);
  if (!b) {
    throw new Error(
      `Falta el bloque "${id}" en src/contenido/rotulos.json. Revisa el archivo de textos.`,
    );
  }
  return b;
};

export const inicioFrames = (b: Bloque, fps: number) => Math.round(b.inicio_s * fps);
export const duracionFrames = (b: Bloque, fps: number) =>
  Math.max(1, Math.round((b.fin_s - b.inicio_s) * fps));

// ---- ¿Existe un archivo en public/?
// 1) getStaticFiles(): lista viva en el Studio y congelada al empaquetar para el render.
// 2) Respaldo: src/contenido/archivos.json, que escribe `npm run preparar`.
export const existe = (nombre: string): boolean => {
  const vivos = getStaticFiles();
  if (vivos.length > 0) {
    return vivos.some((f) => f.name.split("\\").join("/") === nombre);
  }
  return (lista.archivos as string[]).includes(nombre);
};
