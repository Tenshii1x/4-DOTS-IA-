import React from "react";
import { AbsoluteFill, Easing, interpolate, useCurrentFrame, useVideoConfig } from "remotion";
import { bloque } from "../contenido";
import { ETIQUETAS } from "../contenido/etiquetas";
import { IMPACTO as S } from "../contenido/sincronia";
import { COLOR, FUENTE_TEXTO, MARGEN_X, MARGEN_Y } from "../tema";
import { Escena, Etiqueta, entrada, estiloTexto, estiloTitulo } from "./comunes";

// Iconos simples (trazo) para cada producto, en orden.
const ICONOS: React.ReactNode[] = [
  // casa con caja: mudanza
  <g key="0">
    <path d="M8 30 L32 10 L56 30" />
    <path d="M14 26 V54 H50 V26" />
    <rect x="25" y="36" width="14" height="12" />
  </g>,
  // camión: flete
  <g key="1">
    <rect x="6" y="18" width="32" height="24" />
    <path d="M38 26 H50 L58 34 V42 H38" />
    <circle cx="18" cy="46" r="5" />
    <circle cx="48" cy="46" r="5" />
  </g>,
  // flecha de retorno: espacio de retorno
  <g key="2">
    <path d="M50 22 H18 A10 10 0 0 0 18 42 H46" />
    <path d="M40 34 L48 42 L40 50" />
    <path d="M42 14 L50 22 L42 30" />
  </g>,
];

export const Impacto: React.FC<{ readonly fundido?: number }> = ({ fundido = 0 }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const b = bloque("impacto");
  const productos = b.productos ?? [];

  return (
    <Escena fundido={fundido} fondo={COLOR.marino}>
      <AbsoluteFill
        style={{
          background: `radial-gradient(circle at 50% 0%, ${COLOR.marinoClaro} 0%, ${COLOR.marino} 60%)`,
          padding: `${MARGEN_Y - 10}px ${MARGEN_X}px`,
          display: "flex",
          flexDirection: "column",
          gap: 28,
        }}
      >
        <Etiqueta style={entrada(frame, 4)}>{ETIQUETAS.impacto}</Etiqueta>
        <h2 style={{ ...estiloTitulo, color: COLOR.crema, fontSize: 84, ...entrada(frame, 10, 22) }}>
          {b.titulo}
        </h2>
        <div style={{ display: "flex", gap: 36, marginTop: 26 }}>
          {productos.map((p, i) => {
            const desde = Math.round((([S.mudanza, S.flete, S.retorno][i] ?? S.retorno) - b.inicio_s) * fps);
            return (
              <div
                key={p.nombre}
                style={{
                  flex: 1,
                  backgroundColor: COLOR.crema,
                  borderRadius: 30,
                  padding: "40px 40px 44px",
                  display: "flex",
                  flexDirection: "column",
                  gap: 22,
                  boxShadow: "0 30px 70px rgba(0,0,0,0.35)",
                  opacity: interpolate(frame, [desde, desde + 14], [0, 1], {
                    extrapolateLeft: "clamp",
                    extrapolateRight: "clamp",
                  }),
                  translate: interpolate(frame, [desde, desde + 22], ["0px 60px", "0px 0px"], {
                    extrapolateLeft: "clamp",
                    extrapolateRight: "clamp",
                    easing: Easing.bezier(0.16, 1, 0.3, 1),
                  }),
                }}
              >
                <svg
                  width={84}
                  height={84}
                  viewBox="0 0 64 64"
                  fill="none"
                  stroke="#A64513"
                  strokeWidth={4}
                  strokeLinecap="round"
                  strokeLinejoin="round"
                >
                  {ICONOS[i % ICONOS.length]}
                </svg>
                <span style={{ ...estiloTitulo, color: COLOR.marino, fontSize: 50, minHeight: 104 }}>{p.nombre}</span>
                <div style={{ height: 3, backgroundColor: COLOR.cremaOscuro, borderRadius: 2 }} />
                <span
                  style={{
                    fontFamily: FUENTE_TEXTO,
                    fontWeight: 700,
                    fontSize: 24,
                    letterSpacing: "0.14em",
                    textTransform: "uppercase",
                    color: COLOR.verde,
                  }}
                >
                  {ETIQUETAS.quienPaga}
                </span>
                <span style={{ ...estiloTexto, color: COLOR.marino, fontSize: 36, fontWeight: 500 }}>
                  {p.quien_paga}
                </span>
              </div>
            );
          })}
        </div>
        {b.subtitulo ? (
          <div
            style={{
              alignSelf: "flex-start",
              marginTop: 18,
              display: "flex",
              alignItems: "center",
              gap: 18,
              padding: "18px 30px",
              borderRadius: 999,
              backgroundColor: COLOR.crema,
              color: COLOR.marino,
            ...entrada(frame, Math.round((S.conexion - b.inicio_s) * fps), 12),
            }}
          >
            <span style={{ width: 16, height: 16, borderRadius: 8, backgroundColor: "#A64513" }} />
            <span style={{ ...estiloTexto, fontSize: 44, fontWeight: 700 }}>{b.subtitulo}</span>
          </div>
        ) : null}
      </AbsoluteFill>
    </Escena>
  );
};
