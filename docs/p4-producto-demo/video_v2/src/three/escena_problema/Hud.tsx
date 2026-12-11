import React from "react";
import { Easing, spring, useVideoConfig } from "remotion";
import { COLOR } from "../../tema";
import { estiloTitulo } from "../../escenas/comunes";
import { CORTES, mezcla, seg, suave } from "./linea";

const ALERTA = "#FF8A81";

const Reloj: React.FC<{ minutos: number }> = ({ minutos }) => (
  <svg width={252} height={252} viewBox="-100 -100 200 200" aria-label="Reloj avanzando">
    <circle r={91} fill="#162036" stroke="#B8AA9F" strokeWidth={1.5} />
    <circle r={80} fill="none" stroke="#5B677E" strokeWidth={1} />
    {Array.from({ length: 60 }, (_, i) => (
      <line key={i} x1={0} x2={0} y1={-74} y2={i % 5 === 0 ? -63 : -70}
        stroke={i % 5 === 0 ? COLOR.crema : "#6C7485"} strokeWidth={i % 5 === 0 ? 3 : 1}
        transform={`rotate(${i * 6})`} />
    ))}
    <line x1={0} x2={0} y1={7} y2={-39} stroke={COLOR.crema} strokeWidth={7} strokeLinecap="round" transform={`rotate(${272 + minutos / 2})`} />
    <line x1={0} x2={0} y1={10} y2={-63} stroke={ALERTA} strokeWidth={4} strokeLinecap="round" transform={`rotate(${22 + minutos * 6})`} />
    <circle r={5} fill={ALERTA} />
  </svg>
);

const Viaje: React.FC<{ activo: boolean }> = ({ activo }) => (
  <svg width={52} height={40} viewBox="0 0 52 40" fill="none" style={{ opacity: activo ? 1 : .23 }}>
    <path d="M4 8h28v22H4zM32 15h9l7 8v7H32z" stroke="currentColor" strokeWidth="2.5" strokeLinejoin="round" />
    <circle cx="14" cy="31" r="4.5" fill="#192639" stroke="currentColor" strokeWidth="2.5" />
    <circle cx="39" cy="31" r="4.5" fill="#192639" stroke="currentColor" strokeWidth="2.5" />
  </svg>
);

export const ProblemaHud: React.FC<{ t: number }> = ({ t }) => {

  const { fps } = useVideoConfig();
  const viaje = t >= CORTES.tercero ? 3 : t >= CORTES.regreso ? 2 : 1;
  const golpe = [CORTES.partida, CORTES.regreso, CORTES.tercero][viaje - 1];
  const entrada = spring({ frame: Math.max(0, Math.round((t - golpe) * fps)), fps, config: { stiffness: 130, damping: 17, mass: .85 } });

  if (t >= CORTES.partida && t < CORTES.reloj) {
    return (
      <div style={{ position: "absolute", top: 106, left: 112, display: "flex", alignItems: "center", gap: 18,
        border: "1px solid #A7B6C05C", borderRadius: 70, background: "#192639EA", color: viaje === 3 ? ALERTA : COLOR.naranja,
        padding: "6px 26px", transform: `translateY(${(1 - entrada) * -11}px)` }}>
        { [1, 2, 3].map((n) => <Viaje key={n} activo={n <= viaje} />) }
        <span style={{ ...estiloTitulo, fontSize: 39, marginLeft: 7 }}>{viaje}</span>
      </div>
    );
  }

  if (t < CORTES.reloj || t >= CORTES.interior) return null;
  const avance = seg(t, 15.83, 18.36, Easing.inOut(Easing.sin));
  const costo = Math.round(mezcla(120, 360, avance) / 5) * 5;
  const a = seg(t, 15.36, 15.81, suave);
  return (
    <div style={{ position: "absolute", right: 196, top: 285, width: 470, minHeight: 478,
      display: "grid", justifyItems: "center", alignContent: "center", gap: 32,
      color: COLOR.crema, background: "linear-gradient(145deg,#17253BF0,#10192CF7)",
      borderRadius: 34, border: "1px solid #D4AB8861", boxShadow: "0 24px 90px #16152180",
      opacity: a, transform: `translateY(${(1 - a) * 16}px)` }}>
      <Reloj minutos={183 * avance} />
      <div style={{ display: "flex", alignItems: "center", gap: 20, ...estiloTitulo, fontVariantNumeric: "tabular-nums", fontSize: 72 }}>
        <span style={{ color: ALERTA, fontSize: 48 }}>$</span>
        <span>{t >= 18.53 ? "?" : costo}</span>
        <svg width="42" height="44" viewBox="0 0 42 44" fill="none">
          <path d="M6 34 33 7M15 7h18v18" stroke={ALERTA} strokeWidth="4" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      </div>
    </div>
  );
};
