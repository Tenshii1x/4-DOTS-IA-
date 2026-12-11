import React from "react";
import { Easing, interpolate } from "remotion";
import { COLOR, FUENTE_TEXTO } from "../../tema";
import { estiloTitulo } from "../../escenas/comunes";
import { GOLPES_VIAJE, seg } from "./linea";

const ALERTA = "#FF777A";

const Reloj: React.FC<{ readonly t: number }> = ({ t }) => {
  const minutos = interpolate(t, [4.7, 8.7, 12.4, 22], [0, 65, 142, 231], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  return (
    <svg width={164} height={164} viewBox="-100 -100 200 200" aria-label="Reloj avanzando">
      <circle r={90} fill="#10182B" stroke="#F4F1EA" strokeWidth={2} />
      {Array.from({ length: 12 }, (_, i) => (
        <line key={i} x1={0} x2={0} y1={-82} y2={i % 3 === 0 ? -64 : -73} stroke={COLOR.crema} strokeWidth={i % 3 === 0 ? 4 : 2} transform={`rotate(${i * 30})`} />
      ))}
      <line x1={0} x2={0} y1={10} y2={-44} stroke={COLOR.crema} strokeWidth={6} strokeLinecap="round" transform={`rotate(${268 + minutos / 2})`} />
      <line x1={0} x2={0} y1={14} y2={-68} stroke={ALERTA} strokeWidth={4} strokeLinecap="round" transform={`rotate(${minutos * 6})`} />
      <circle r={5} fill={ALERTA} />
    </svg>
  );
};

export const ProblemaHud: React.FC<{ readonly t: number }> = ({ t }) => {
  const viaje = GOLPES_VIAJE.filter((inicio) => t >= inicio).length;
  const pulso = viaje === 0 ? 0 : 1 - seg(t, GOLPES_VIAJE[viaje - 1], GOLPES_VIAJE[viaje - 1] + .35);
  const mostrarViajes = seg(t, 4.3, 4.65) * (1 - seg(t, 12.8, 13.45));
  const pasaTiempo = seg(t, 8.6, 9.2) * (1 - seg(t, 13.2, 13.7));
  const huecos = seg(t, 14.1, 14.7) * (1 - seg(t, 17.3, 17.75));
  const duda = seg(t, 17.9, 18.5, Easing.out(Easing.cubic));
  const inicio = seg(t, .2, .85) * (1 - seg(t, 3, 3.25));

  return (
    <>
      <div style={{ position: "absolute", right: 120, top: 642, width: 660, opacity: inicio, transform: `translateY(${(1 - inicio) * 22}px)` }}>
        <div style={{ fontFamily: FUENTE_TEXTO, fontSize: 24, fontWeight: 700, letterSpacing: ".18em", color: COLOR.naranja }}>EL DÍA DE LA MUDANZA</div>
        <h1 style={{ ...estiloTitulo, textWrap: "pretty", fontSize: 94, marginTop: 18, color: COLOR.crema }}>Lucía contó con un solo viaje.</h1>
      </div>
      <div style={{ position: "absolute", top: 115, left: 116, opacity: mostrarViajes, color: viaje === 3 ? ALERTA : COLOR.naranja }}>
        <div style={{ fontFamily: FUENTE_TEXTO, fontSize: 26, fontWeight: 700, letterSpacing: ".18em" }}>VIAJE</div>
        <div style={{ ...estiloTitulo, fontVariantNumeric: "tabular-nums", fontSize: 180, transform: `translateX(${pulso * 16}px)` }}>{String(Math.max(1, viaje)).padStart(2, "0")}</div>
        <div style={{ display: "flex", gap: 10 }}>
          {[1, 2, 3].map((n) => <span key={n} style={{ display: "block", width: 34, height: 4, background: n <= viaje ? "currentColor" : "#8E7D7E" }} />)}
        </div>
      </div>
      <div style={{ position: "absolute", right: 116, top: 112, display: "flex", alignItems: "center", flexDirection: "column", gap: 24, opacity: pasaTiempo, color: COLOR.crema }}>
        <Reloj t={t} />
        <div style={{ ...estiloTitulo, fontSize: 36 }}>Horas perdidas</div>
      </div>
      <div style={{ position: "absolute", left: 116, bottom: 118, opacity: huecos, borderLeft: `5px solid ${ALERTA}`, paddingLeft: 24 }}>
        <div style={{ ...estiloTitulo, fontSize: 67, color: COLOR.crema, textAlign: "left" }}>Espacio<br />desperdiciado</div>
      </div>
      <div style={{ position: "absolute", right: 116, top: 342, width: 690, opacity: duda, transform: `translateX(${(1 - duda) * 55}px)` }}>
        <div style={{ display: "flex", alignItems: "center", gap: 28, marginBottom: 34 }}>
          <Reloj t={t} />
          <div style={{ ...estiloTitulo, fontSize: 40, color: ALERTA }}>El costo sigue subiendo <span style={{ fontSize: 54 }}>↑</span></div>
        </div>
        <h2 style={{ ...estiloTitulo, fontSize: 100, color: COLOR.crema, textWrap: "pretty" }}>¿Cuánto va a costar?</h2>
      </div>
    </>
  );
};
