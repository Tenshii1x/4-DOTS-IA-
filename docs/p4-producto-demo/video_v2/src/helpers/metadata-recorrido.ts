import { staticFile } from "remotion";
import { existe } from "../contenido";
import type { InfoRecorrido } from "../escenas/Recorrido";
import { getMediaMetadata } from "./get-media-metadata";

// Si existe public/recorrido.mp4, lee su tamaño para dar al celular la misma forma.
export const leerRecorrido = async (): Promise<InfoRecorrido> => {
  if (!existe("recorrido.mp4")) {
    return null;
  }
  const src = staticFile("recorrido.mp4");
  try {
    const m = await getMediaMetadata(src);
    return { src, ancho: m.dimensions.width, alto: m.dimensions.height };
  } catch (e) {
    console.warn("No se pudo leer public/recorrido.mp4; se muestra el aviso.", e);
    return null;
  }
};
