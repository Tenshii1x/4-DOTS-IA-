import { Video } from "@remotion/media";
import segundoAngulo from "../../../casos_demo/fotos/c1/sala-01/c1-sala-01-i2-f01.jpg";
import cocina from "../../../casos_demo/fotos/c1/cocina-01/c1-cocina-01-i1-f01.jpg";
import React from "react";
import { AbsoluteFill, Easing, Img, interpolate, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { contenido } from "../contenido";
import { COLOR } from "../tema";
import { Escena, estiloTexto, estiloTitulo } from "./comunes";

export type InfoRecorrido = { src: string; ancho: number; alto: number; duracion: number } | null;

const CASOS = [
  { inicio: 0, titulo: "Una sala, dos ángulos", foto: "casos/caso1.jpg", posicion: "50% 48%" },
  { inicio: 15, titulo: "Foto borrosa", foto: "casos/caso2.jpg", posicion: "50% 53%" },
  { inicio: 27, titulo: "Seis cajas cerradas", foto: "casos/caso3.jpg", posicion: "50% 60%" },
] as const;

const MOVIMIENTO = { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: Easing.inOut(Easing.sin) } as const;
const paso = (t: number, a: number, b: number) => interpolate(t, [a, b], [0, 1], MOVIMIENTO);
const TelefonoRecorrido: React.FC<{ recorrido: InfoRecorrido }> =
  ({ recorrido }) => {

    const relacion = recorrido ? recorrido.ancho / recorrido.alto : 780 / 1688;
    const alto = Math.min(928, 429 / relacion);
    const ancho = alto * relacion;
    return (
      <div style={{
        position: "absolute", left: 1134, top: 35, width: 456, height: 1010,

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
                <Video src={recorrido.src} muted objectFit="contain"
                  style={{ display: "block", width: "100%", height: "100%" }} />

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
    const indice = t < CASOS[1].inicio ? 0 : t < CASOS[2].inicio ? 1 : 2;
    const caso = CASOS[indice];
    const local = t - caso.inicio;
    const entrada = paso(local, 0, .32);
    const cambioFoto = indice === 1 ? paso(t, 22.35, 22.7) : 0;
    const titulo = indice === 0 && t >= 11 ? "La cocina" : cambioFoto > .5 ? "Nueva foto" : caso.titulo;
    const rotulos = contenido.rotulos_recorrido;
    const rotulo = rotulos.find((r) => t >= r.inicio_s && t < r.fin_s) ?? rotulos[rotulos.length - 1];
    const acento = rotulo.tipo === "decision" ? COLOR.naranja : "#6FE0C0";
    const etiqueta = rotulo.etiqueta ?? "Inventario";
    const detalle = rotulo.texto;
    const visibilidad = .72 + .28 * paso(local, 0, .24);
    const salidaCapitulo = indice < CASOS.length - 1 ? 1 - paso(t, CASOS[indice + 1].inicio - .16, CASOS[indice + 1].inicio) : 1;

    return (
      <Escena fundido={fundido} fondo={COLOR.marinoProfundo}>
        <AbsoluteFill style={{ background: "radial-gradient(ellipse at 73% 46%, #294764, #15243D 51%, #0C1528 89%)" }} />
        <TelefonoRecorrido recorrido={recorrido} />
        <div style={{
          position: "absolute", left: 136, top: 101, width: 788, opacity: salidaCapitulo,
          transformOrigin: "left top", transform: `translate(${(1 - entrada) * -22}px, 0)`,
        }}>
          <div style={{ ...estiloTexto, fontSize: 26, fontWeight: 700, letterSpacing: ".055em", color: COLOR.naranja, marginBottom: 18 }}>
            Caso {indice + 1} de 3 · Demo con datos simulados
          </div>
          <h2 style={{ ...estiloTitulo, maxWidth: 795, color: COLOR.crema, fontSize: 65, letterSpacing: "-.035em", minHeight: 114, textWrap: "initial" }}>
            {titulo}
          </h2>
          <div style={{ position: "relative", width: "100%", height: 413, overflow: "hidden", borderRadius: 25,
            border: "1px solid #E8E0D557", background: "#152036", boxShadow: "0 18px 45px #050C1D77" }}>
            <Img src={staticFile(caso.foto)} style={{ width: "100%", height: "100%", objectFit: "cover", objectPosition: caso.posicion }} />
            {indice === 0 && [segundoAngulo, cocina].map((src, i) => (
              <Img key={src} src={src} style={{
                position: "absolute", inset: 0, width: "100%", height: "100%", objectFit: "cover",
                objectPosition: i === 0 ? "50% 62%" : "50% 58%",
                opacity: i === 0 ? paso(t, 6.55, 6.86) : paso(t, 10.85, 11.15),
              }} />
            ))}
            {cambioFoto > 0 && (
              <Img src={staticFile("casos/caso2-clara.jpg")} style={{
                position: "absolute", inset: 0, width: "100%", height: "100%", objectFit: "cover", objectPosition: "50% 54%", opacity: cambioFoto,
              }} />
            )}
          </div>
          <div style={{ marginTop: 37, opacity: visibilidad, borderLeft: `4px solid ${acento}`, paddingLeft: 25,
            translate: `0 ${(1 - visibilidad) * 10}px` }}>
            <div style={{ ...estiloTexto, color: acento, fontSize: 28, fontWeight: 700, letterSpacing: ".035em" }}>{etiqueta}</div>
            <p style={{ ...estiloTitulo, color: COLOR.crema, fontSize: 40, lineHeight: 1.12, marginTop: 13, textWrap: "pretty" }}>{detalle}</p>
          </div>
        </div>
        <div style={{ position: "absolute", left: 136, bottom: 87, width: 788, opacity: visibilidad, display: "flex", gap: 14 }}>
          {CASOS.map((capitulo, i) => (
            <div key={capitulo.inicio} style={{ flex: 1, height: 4, borderRadius: 4, overflow: "hidden", background: "#40516A" }}>
              <div style={{ background: i === indice ? acento : "#8798A9", height: "100%",
                width: `${100 * Math.max(0, Math.min(1, (t - capitulo.inicio) / ((CASOS[i + 1]?.inicio ?? 54) - capitulo.inicio)))}%` }} />
            </div>
          ))}
        </div>
      </Escena>
    );
  };
