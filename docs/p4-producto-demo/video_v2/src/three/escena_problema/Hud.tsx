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
  const mostrarViajes = seg(t, 4.55, 4.72) * (1 - seg(t, 13.38, 13.6));
  const pasaTiempo = seg(t, 8.85, 9.1) * (1 - seg(t, 13.38, 13.6));
  const huecos = seg(t, 13.65, 13.95) * (1 - seg(t, 16.5, 16.75));
  const duda = seg(t, 16.75, 17.12, Easing.out(Easing.cubic));
  const inicio = seg(t, .2, .75) * (1 - seg(t, 3.4, 3.65));
  const costo = Math.round(interpolate(t, [17, 19.15], [120, 360], {
    extrapolateLeft: "clamp", extrapolateRight: "clamp",
  }) / 20) * 20;

  return (
    <>
      <div style={{ position: "absolute", right: 120, bottom: 117, width: 645, opacity: inicio, padding: "26px 34px", borderRadius: 26, background: "#10182B" }}>
        <div style={{ fontFamily: FUENTE_TEXTO, fontSize: 24, fontWeight: 700, letterSpacing: ".18em", color: COLOR.naranja }}>EL DÍA DE LA MUDANZA</div>
        <h1 style={{ ...estiloTitulo, textWrap: "pretty", fontSize: 76, marginTop: 18, color: COLOR.crema }}>Lucía contó con un solo viaje.</h1>
      </div>
      <div style={{ position: "absolute", top: 90, left: 104, opacity: mostrarViajes, color: viaje === 3 ? "#FF9497" : COLOR.naranja, padding: "20px 28px 23px", borderRadius: 24, background: "#10182B" }}>
        <div style={{ fontFamily: FUENTE_TEXTO, fontSize: 26, fontWeight: 700, letterSpacing: ".18em" }}>VIAJE</div>
        <div style={{ ...estiloTitulo, fontVariantNumeric: "tabular-nums", fontSize: 132 }}>{String(viaje).padStart(2, "0")}</div>
        <div style={{ display: "flex", gap: 10 }}>
          {[1, 2, 3].map((n) => <span key={n} style={{ display: "block", width: 34, height: 4, background: n <= viaje ? "currentColor" : "#8E7D7E" }} />)}
        </div>
      </div>
      <div style={{ position: "absolute", right: 104, top: 90, display: "flex", alignItems: "center", flexDirection: "column", gap: 18, opacity: pasaTiempo, color: COLOR.crema, padding: "20px 26px", borderRadius: 24, background: "#10182B" }}>
        <Reloj t={t} />
        <div style={{ ...estiloTitulo, fontSize: 36 }}>Horas perdidas</div>
      </div>
      <div style={{ position: "absolute", left: 116, bottom: 118, opacity: huecos, borderLeft: `5px solid ${ALERTA}`, paddingLeft: 24 }}>
        <div style={{ ...estiloTitulo, fontSize: 67, color: COLOR.crema, textAlign: "left" }}>Espacio<br />desperdiciado</div>
      </div>
      <div style={{ position: "absolute", right: 112, top: 282, width: 670, opacity: duda, padding: "32px 40px", borderRadius: 30, background: "#10182B" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 26, marginBottom: 20 }}>
          <Reloj t={t} />
          <div>
            <div style={{ ...estiloTitulo, fontSize: 35, color: "#FF9497" }}>El costo sigue subiendo ↑</div>
            <div style={{ ...estiloTitulo, fontVariantNumeric: "tabular-nums", fontSize: 84, color: COLOR.crema, marginTop: 12 }}>US$ {t >= 19.35 ? "???" : costo}</div>
          </div>
        </div>
        <h2 style={{ ...estiloTitulo, fontSize: 70, color: COLOR.crema, textWrap: "pretty" }}>¿Cuánto va a costar?</h2>
      </div>
    </>
  );
};
