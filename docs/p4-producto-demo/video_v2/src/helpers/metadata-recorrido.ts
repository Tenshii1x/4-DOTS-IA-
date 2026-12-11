import { staticFile } from "remotion";
import { existe } from "../contenido";
import type { InfoRecorrido } from "../escenas/Recorrido";
import { getMediaMetadata } from "./get-media-metadata";

// Cambiar este archivo en public/ para usar la captura del frontend real.
const ARCHIVO_RECORRIDO = "recorrido.mp4";

export const leerRecorrido = async (): Promise<InfoRecorrido> => {
  if (!existe(ARCHIVO_RECORRIDO)) return null;
  const src = staticFile(ARCHIVO_RECORRIDO);
  try {
    const m = await getMediaMetadata(src);
    return { src, ancho: m.dimensions.width, alto: m.dimensions.height, duracion: m.durationInSeconds };
  } catch (e) {
    console.warn(`No se pudo leer public/${ARCHIVO_RECORRIDO}; se muestra el aviso.`, e);
    return null;
  }
};
