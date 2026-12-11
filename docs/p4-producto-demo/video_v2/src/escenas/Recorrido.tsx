import React from "react";
import { Video } from "@remotion/media";
import { AbsoluteFill, Easing, Img, interpolate, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { contenido } from "../contenido";
import { COLOR, FUENTE_TEXTO } from "../tema";
import { Escena, estiloTexto, estiloTitulo } from "./comunes";

export type InfoRecorrido = { src: string; ancho: number; alto: number } | null;

const CASOS = [
  { titulo: "De fotos a inventario", foto: "casos/caso1.jpg", inicio: 0 },
  { titulo: "Una foto no basta", foto: "casos/caso2.jpg", inicio: 15 },
  { titulo: "¿Qué hay en las cajas?", foto: "casos/caso3.jpg", inicio: 33 },
] as const;

const R = contenido.rotulos_recorrido;
const ANCHO = 780;
const ALTO = 984;

// Centramos la zona relevante de la grabación. Y es una fracción de la altura original.
const TIEMPOS = [0, 2, 5, 8, 10, 12, 15, 17, 19, 21, 23, 25, 28, 30, 33, 36, 38, 40.9, 41.6, 42.45, 44, 45, 49, 51, 55];
const CENTROS = [.29, .30, .39, .46, .49, .60, .69, .68, .68, .68, .65, .68, .68, .49, .56, .65, .66, .72, .40, .37, .59, .66, .66, .68, .68];

export const Recorrido: React.FC<{
  readonly fundido?: number;
  readonly recorrido: InfoRecorrido;
}> = ({ fundido = 0, recorrido }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const t = frame / fps;
  const indice = t < CASOS[1].inicio ? 0 : t < CASOS[2].inicio ? 1 : 2;
  const caso = CASOS[indice];
  const rotulo = R.find((r) => t >= r.inicio_s && t < r.fin_s) ?? R[R.length - 1];
  const movimiento = { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: Easing.inOut(Easing.sin) } as const;
  const centro = interpolate(t, TIEMPOS, CENTROS, movimiento);
  const altoVideo = ANCHO * (recorrido ? recorrido.alto / recorrido.ancho : 1688 / 780);
  const y = Math.min(0, Math.max(ALTO - altoVideo, ALTO / 2 - centro * altoVideo));
  const decision = rotulo.tipo === "decision";
  const acento = decision ? COLOR.naranja : "#2EE6A6";
  const estado = t >= 51.5 ? "Documentos y seguimiento" : t >= 43.15 ? "Cotización del agente" : decision ? "Decisión del agente" : t >= 37.5 && indice === 2 ? "Contenido confirmado" : "Inventario";
  const fotoClara = indice === 1 ? interpolate(t, [22.65, 23.1], [0, 1], movimiento) : 0;

  return (
    <Escena fundido={fundido} fondo={COLOR.marinoProfundo}>
      <AbsoluteFill style={{ background: "radial-gradient(ellipse at 73% 46%, #243D61, #13213C 53%, #0C1528 90%)" }} />
      <div style={{ position: "absolute", left: 108, top: 94, width: 674, height: 892, display: "flex", flexDirection: "column" }}>
        <div style={{ fontFamily: FUENTE_TEXTO, color: COLOR.naranja, fontSize: 23, fontWeight: 700, letterSpacing: ".16em", textTransform: "uppercase" }}>Cotiza Carga · Demo real</div>
        <h2 style={{ ...estiloTitulo, fontSize: 84, color: COLOR.crema, marginTop: 32, height: 192 }}>{caso.titulo}</h2>
        <div style={{ position: "relative", width: 674, height: 275, flexShrink: 0, overflow: "hidden", borderRadius: 20 }}>
          <Img src={staticFile(caso.foto)} style={{ width: "100%", height: "100%", objectFit: "cover", objectPosition: "center 52%" }} />
          {fotoClara > 0 ? <Img src={staticFile("casos/caso2-clara.jpg")} style={{ position: "absolute", inset: 0, width: "100%", height: "100%", objectFit: "cover", objectPosition: "center 57%", opacity: fotoClara }} /> : null}
        </div>
        <div style={{ marginTop: 38, borderLeft: `5px solid ${acento}`, padding: "0 0 0 28px", minHeight: 198 }}>
          <div style={{ ...estiloTexto, color: acento, fontSize: 22, fontWeight: 700, letterSpacing: ".14em", textTransform: "uppercase" }}>{estado}</div>
          <p style={{ ...estiloTitulo, color: COLOR.crema, fontSize: 43, marginTop: 16, textWrap: "pretty" }}>{rotulo.texto}</p>
        </div>
        <div style={{ display: "flex", gap: 18, marginTop: "auto" }}>
          {CASOS.map((c, i) => {
            const fin = CASOS[i + 1]?.inicio ?? 55;
            const progreso = interpolate(t, [c.inicio, fin], [0, 100], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
            return (
              <div key={c.foto} style={{ flex: 1, fontFamily: FUENTE_TEXTO, fontSize: 24, color: indice === i ? COLOR.crema : COLOR.texto2 }}>
                Caso {i + 1}
                <div style={{ marginTop: 12, height: 4, background: "#35435E" }}>
                  <div style={{ height: "100%", width: `${progreso}%`, background: indice === i ? acento : "#2EE6A6" }} />
                </div>
              </div>
            );
          })}
        </div>
      </div>
      <div style={{ position: "absolute", top: 33, left: 936, padding: 14, background: "#0C1528", borderRadius: 38, border: "1px solid #526482", boxShadow: "0 24px 90px #070D19" }}>
        <div style={{ position: "relative", width: ANCHO, height: ALTO, borderRadius: 24, overflow: "hidden", background: "#E9EEF5" }}>
          {recorrido ? (
            <Video src={recorrido.src} muted playbackRate={0.997} style={{ position: "absolute", width: ANCHO, height: altoVideo, left: 0, top: y }} />
          ) : (
            <AbsoluteFill style={{ justifyContent: "center", textAlign: "center", ...estiloTexto, color: COLOR.marino, fontSize: 38 }}>Grabación del recorrido no disponible</AbsoluteFill>
          )}
        </div>
      </div>
    </Escena>
  );
};
