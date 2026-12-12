import { Video } from "@remotion/media";
import React from "react";
import { AbsoluteFill, Easing, Img, interpolate, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { contenido } from "../contenido";
import { COLOR } from "../tema";
import { Escena, estiloTexto, estiloTitulo } from "./comunes";

export type InfoRecorrido = { src: string; ancho: number; alto: number; duracion: number } | null;

const CASOS = [
  { inicio: 0, titulo: "Foto clara", foto: "casos/caso1.jpg", posicion: "50% 48%" },
  { inicio: 15, titulo: "Foto mala → pide otra", foto: "casos/caso2.jpg", posicion: "50% 53%" },
  { inicio: 27, titulo: "Cajas cerradas → pregunta", foto: "casos/caso3.jpg", posicion: "50% 60%" },
] as const;

const MOVIMIENTO = { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: Easing.inOut(Easing.sin) } as const;
const paso = (t: number, a: number, b: number) => interpolate(t, [a, b], [0, 1], MOVIMIENTO);
const ventana = (t: number, desde: number, hasta: number) =>
  paso(t, desde, desde + .35) * (1 - paso(t, hasta - .35, hasta));

const marcos = [
  { desde: 6.14, hasta: 8.9, color: "#31AA8C", tiempos: [6.14, 7.16, 8.07, 8.9], centros: [33, 33, 10, 10], h: 10 },
  { desde: 17.8, hasta: 22.7, color: "#D57F45", tiempos: [17.8, 21.04, 21.68, 22.7], centros: [66, 66, 47.8, 47.8], h: 20.1 },
  { desde: 36.25, hasta: 39.62, color: "#D57F45", tiempos: [36.25, 37.32, 37.8, 39.62], centros: [71, 71, 66, 66], h: 15 },
] as const;

const TelefonoRecorrido: React.FC<{ recorrido: InfoRecorrido; t: number; entrada: number }> =
  ({ recorrido, t, entrada }) => {
    const { fps } = useVideoConfig();
    const enfoque = marcos.find(({ desde, hasta }) => t >= desde && t < hasta);
    const pulso = enfoque ? ventana(t, enfoque.desde, enfoque.hasta) : 0;
    const y = enfoque ? interpolate(t, enfoque.tiempos, enfoque.centros, MOVIMIENTO) : 0;
    const escala = .952 + .048 * entrada + .012 * pulso;
    const relacion = recorrido ? recorrido.ancho / recorrido.alto : 780 / 1688;
    const alto = Math.min(928, 429 / relacion);
    const ancho = alto * relacion;
    // Reservamos el último fotograma de la fuente para cubrir el cierre del bloque.
    const duracionBloque = 55;
    const velocidad = recorrido ? Math.max(.01, recorrido.duracion - 2 / fps) / duracionBloque : 1;
    return (
      <div style={{
        position: "absolute", left: 1134, top: 35, width: 456, height: 1010,
        opacity: entrada, transform: `translateX(${(1 - entrada) * 66}px) scale(${escala})`,
        borderRadius: 65, background: "linear-gradient(136deg,#687887 0%,#A1ACB4 15%,#384552 33%,#191F2A 74%,#707E8D 100%)",
        border: "1px solid #98A5B6", boxShadow: "0 26px 84px #050B17B8, 0 6px 16px #050A17E0, inset 1px 1px 3px #E5ECF8A0",
      }}>
        {[
          { top: 174, height: 38, side: "left" },
          { top: 235, height: 68, side: "left" },
          { top: 318, height: 68, side: "left" },
          { top: 255, height: 105, side: "right" },
        ].map(({ top, height, side }) => (
          <div key={top} style={{ position: "absolute", [side]: -5, top, width: 6, height,
            borderRadius: 4, background: "linear-gradient(90deg,#252F40,#8192A3)", boxShadow: "0 2px 4px #07101D" }} />
        ))}
        <div style={{ position: "absolute", inset: 7, borderRadius: 59, background: "#090D14", overflow: "hidden",
          border: "1px solid #020407", boxShadow: "inset 0 0 0 2px #171B25" }}>
          <div style={{ position: "absolute", left: "50%", top: 11, translate: "-50% 0", width: 104, height: 22,
            borderRadius: 18, background: "#010206", border: "1px solid #303947", boxShadow: "0 1px 5px #35405267" }}>
            <div style={{ position: "absolute", left: 36, top: 8, width: 27, height: 4, borderRadius: 5, background: "#161F2B" }} />
            <div style={{ position: "absolute", right: 10, top: 6, width: 8, height: 8, borderRadius: 20,
              background: "radial-gradient(circle at 40% 30%,#617988,#1A284B 42%,#080E1A 75%)" }} />
          </div>
          <div style={{ position: "absolute", inset: "39px 5px 26px", display: "grid", placeItems: "center" }}>
            {recorrido ? (
              <div style={{ position: "relative", width: ancho, height: alto, background: "#E9EEF5" }}>
                <Video src={recorrido.src} muted playbackRate={velocidad} objectFit="contain"
                  style={{ display: "block", width: "100%", height: "100%" }} />
                {enfoque && (
                  <div style={{ position: "absolute", pointerEvents: "none", left: "3%", right: "3%", top: `${y}%`,
                    height: `${enfoque.h}%`, opacity: pulso, border: `3px solid ${enfoque.color}`, borderRadius: 9,
                    boxShadow: `0 0 11px ${enfoque.color}66, inset 0 0 8px ${enfoque.color}44` }} />
                )}
              </div>
            ) : (
              <div style={{ ...estiloTexto, textAlign: "center", color: COLOR.crema, fontSize: 28 }}>Grabación del recorrido no disponible</div>
            )}
          </div>
          <div style={{ position: "absolute", bottom: 11, left: "50%", translate: "-50% 0", width: 108,
            height: 4, borderRadius: 4, background: "#A6AEBD" }} />
          <AbsoluteFill style={{ pointerEvents: "none", background: "linear-gradient(129deg,#FFFFFF1E 1%,#FFFFFF05 21%,transparent 38%)" }} />
        </div>
      </div>
    );
  };

export const Recorrido: React.FC<{ readonly fundido?: number; readonly recorrido: InfoRecorrido }> =
  ({ fundido = 0, recorrido }) => {
    const frame = useCurrentFrame();
    const { fps } = useVideoConfig();
    const t = frame / fps;
    const indice = t < 15 ? 0 : t < 33 ? 1 : 2;
    const caso = CASOS[indice];
    const local = t - caso.inicio;
    const entrada = paso(local, .52, 1.31);
    const cambioFoto = indice === 1 ? paso(t, 22.65, 23.1) : 0;
    const rotulos = contenido.rotulos_recorrido;
    const rotulo = rotulos.find((r) => t >= r.inicio_s && t < r.fin_s) ?? rotulos[rotulos.length - 1];
    const decision = (indice === 1 && t >= 17.8 && t < 22.7) || (indice === 2 && t >= 36.25 && t < 39.62);
    const hallazgo = indice === 0 && t >= 6.12;
    const acento = decision ? COLOR.naranja : "#6FE0C0";
    const etiqueta = decision ? "Decisión del agente" : t >= 51.5 ? "Documentos y seguimiento" :
      t >= 43.15 ? "Cotización del agente" : indice === 2 && t >= 39.62 ? "Contenido confirmado" : hallazgo ?
        "Inventario verificado" : "Inventario";
    const detalle = indice === 1 && t < 17.8 ? "La foto del dormitorio llega oscura y borrosa." :
      indice === 2 && t < 36.25 ? "La foto muestra seis cajas cerradas." :
      indice === 2 && decision ? "¿Qué contienen las seis cajas?" : rotulo.texto;
    const visibilidad = paso(local, .97, 1.63);
    const salidaCapitulo = indice < 2 ? 1 - paso(t, CASOS[indice + 1].inicio - .16, CASOS[indice + 1].inicio) : 1;

    return (
      <Escena fundido={fundido} fondo={COLOR.marinoProfundo}>
        <AbsoluteFill style={{ background: "radial-gradient(ellipse at 73% 46%, #294764, #15243D 51%, #0C1528 89%)" }} />
        <TelefonoRecorrido recorrido={recorrido} t={t} entrada={entrada} />
        <div style={{
          position: "absolute", left: 136, top: 101, width: 788, opacity: salidaCapitulo,
          transformOrigin: "left top", transform: `translate(${(1 - entrada) * 508}px, ${(1 - entrada) * 86}px) scale(${1.12 - .12 * entrada})`,
        }}>
          <div style={{ ...estiloTexto, fontSize: 25, fontWeight: 700, letterSpacing: ".14em", color: COLOR.naranja, marginBottom: 18 }}>
            Caso {indice + 1} ·
          </div>
          <h2 style={{ ...estiloTitulo, maxWidth: 795, color: COLOR.crema, fontSize: 66, letterSpacing: "-.035em", minHeight: 160, textWrap: "initial" }}>
            {caso.titulo}
          </h2>
          <div style={{ position: "relative", width: "100%", height: 385, overflow: "hidden", borderRadius: 25,
            border: "1px solid #E8E0D557", background: "#152036", boxShadow: "0 18px 45px #050C1D77" }}>
            <Img src={staticFile(caso.foto)} style={{ width: "100%", height: "100%", objectFit: "cover", objectPosition: caso.posicion }} />
            {cambioFoto > 0 && (
              <Img src={staticFile("casos/caso2-clara.jpg")} style={{
                position: "absolute", inset: 0, width: "100%", height: "100%", objectFit: "cover", objectPosition: "50% 54%", opacity: cambioFoto,
              }} />
            )}
          </div>
          <div style={{ marginTop: 37, opacity: visibilidad, borderLeft: `4px solid ${acento}`, paddingLeft: 25,
            translate: `0 ${(1 - visibilidad) * 10}px` }}>
            <div style={{ ...estiloTexto, color: acento, fontSize: 22, fontWeight: 700, letterSpacing: ".1em" }}>{etiqueta}</div>
            <p style={{ ...estiloTitulo, color: COLOR.crema, fontSize: 40, lineHeight: 1.12, marginTop: 13, textWrap: "pretty" }}>{detalle}</p>
          </div>
        </div>
        <div style={{ position: "absolute", left: 136, bottom: 87, width: 788, opacity: visibilidad, display: "flex", gap: 14 }}>
          {CASOS.map((capitulo, i) => (
            <div key={capitulo.inicio} style={{ flex: 1, height: 4, borderRadius: 4, overflow: "hidden", background: "#40516A" }}>
              <div style={{ background: i === indice ? acento : "#8798A9", height: "100%",
                width: `${100 * Math.max(0, Math.min(1, (t - capitulo.inicio) / ((CASOS[i + 1]?.inicio ?? 55) - capitulo.inicio)))}%` }} />
            </div>
          ))}
        </div>
      </Escena>
    );
  };
