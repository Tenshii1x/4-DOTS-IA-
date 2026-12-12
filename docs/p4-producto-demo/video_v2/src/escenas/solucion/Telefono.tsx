import { ThreeCanvas } from "@remotion/three";
import { useThree } from "@react-three/fiber";
import React, { useLayoutEffect } from "react";
import { AbsoluteFill, Img, staticFile } from "remotion";
import { bloque } from "../../contenido";
import { CASO } from "../../contenido/casoSolucion";
import { SOLUCION as S } from "../../contenido/sincronia";
import { COLOR, FUENTE_TEXTO, FUENTE_TITULO } from "../../tema";
import { Sala } from "../../three/escena_problema/Sala";
import { ip, pulso } from "./util";

const W = 492;
const H = 908;
const crema = COLOR.crema;
const marino = COLOR.marino;
const verde = "#2EE6A6";

const Encuadre: React.FC = () => {
  const camera = useThree((state) => state.camera);
  useLayoutEffect(() => {
    camera.lookAt(-.45, .8, -1.55);
    camera.updateMatrixWorld();
  }, [camera]);
  return null;
};

const Visor: React.FC<{ t: number }> = ({ t }) => {
  const capturada = t >= S.fotografia;
  const analiza = t >= S.reconoce;
  const flash = capturada ? ip(t, [S.fotografia, S.fotografia + .23], [.92, 0]) : 0;
  return (
    <>
      <div style={{ position: "absolute", left: 0, top: 86 }}>
        <ThreeCanvas width={W} height={632} camera={{ position: [-.37, 1.62, 4.7], fov: 47 }}>
          <Encuadre />
          <color attach="background" args={["#BCA28B"]} />
          <ambientLight color="#FFE4CD" intensity={.75} />
          <directionalLight color="#FFD0A7" position={[7, 6, 4]} intensity={2.15} />
          <directionalLight color="#FFAE73" position={[-5, 2, -2]} intensity={.83} />
          <Sala despues={false} foto />
        </ThreeCanvas>
        <div style={{ position: "absolute", inset: 0, background: "#fff", opacity: flash }} />
        {analiza && <div style={{
          position: "absolute", left: 29, top: 274, width: 285, height: 137, border: `3px solid ${verde}`,
          borderRadius: 10, boxSizing: "border-box",
        }}>
          <span style={{ position: "absolute", bottom: "100%", padding: "4px 12px", borderRadius: "8px 8px 0 0", background: verde, color: marino, fontSize: 27, fontWeight: 700 }}>Sofá</span>
        </div>}
      </div>
      <div style={{ position: "absolute", bottom: 0, left: 0, right: 0, height: 208, display: "grid", placeContent: "center", justifyItems: "center", gap: 16, background: "#111C30", color: crema }}>
        {capturada ? (
          <span style={{ fontSize: 29, fontWeight: 700 }}>{analiza ? "Sofá, lámpara y 6 cajas" : "✓ Foto capturada"}</span>
        ) : (
          <>
            <div style={{ width: 81, height: 81, borderRadius: "50%", border: "5px solid white", boxShadow: "inset 0 0 0 5px #111C30", background: crema }} />
            <span style={{ fontSize: 25 }}>Tomar foto</span>
          </>
        )}
      </div>
    </>
  );
};

const Conversacion: React.FC<{ t: number }> = ({ t }) => (
  <div style={{ position: "absolute", inset: "132px 25px auto", display: "grid", gap: 24, color: marino }}>
    <div style={{ fontSize: 26, fontWeight: 700, color: "#4D5E76" }}>6 cajas cerradas</div>
    <div style={{ background: "white", borderRadius: "24px 24px 24px 6px", padding: "24px 26px", boxShadow: "0 7px 22px #13213C16" }}>
      <div style={{ fontSize: 22, fontWeight: 700, color: "#276350", marginBottom: 8 }}>Agente</div>
      <div style={{ fontSize: 37, lineHeight: 1.14, fontWeight: 700 }}>¿Qué contienen estas cajas?</div>
    </div>
    {t >= S.respuesta && <div style={{ background: "#D7F5EA", borderRadius: "24px 24px 6px 24px", padding: "22px 26px", marginLeft: 27 }}>
      <div style={{ fontSize: 22, fontWeight: 700, color: "#276350", marginBottom: 8 }}>Lucía</div>
      <div style={{ fontSize: 30, lineHeight: 1.24, fontWeight: 650 }}>{CASO.respuesta}</div>
    </div>}
  </div>
);

const Cotizacion: React.FC<{ t: number }> = ({ t }) => {
  const pdfListo = t >= S.pdfListo;
  const pedidoListo = t >= S.pedidoListo;
  const toque = pdfListo ? S.pedido : S.pdf;
  const pulsoToque = pulso(t, toque - .03, toque + .27);
  const onda = ip(t, [toque, toque + .27], [0, 1]);
  return (
    <div style={{ position: "absolute", inset: "114px 21px 42px", color: marino, display: "flex", flexDirection: "column", gap: 18 }}>
      <div style={{ borderRadius: 24, background: "white", padding: "23px 26px", boxShadow: "0 7px 24px #13213C18" }}>
        <div style={{ fontSize: 28, fontWeight: 700 }}>Inventario confirmado</div>
        <div style={{ fontSize: 24, color: "#4D5E76", marginTop: 6 }}>{CASO.piezas} piezas · Sofá, lámpara y {CASO.cajas} cajas</div>
        <div style={{ display: "flex", justifyContent: "space-between", marginTop: 18, fontFamily: FUENTE_TITULO, fontWeight: 700, fontSize: 43, fontVariantNumeric: "tabular-nums" }}>
          <span>{CASO.m3} m³</span><span>{CASO.kg} kg</span>
        </div>
      </div>
      {t >= S.recomienda && <div style={{ borderRadius: 24, background: "white", padding: "23px 26px", boxShadow: "0 7px 24px #13213C18" }}>
        <div style={{ fontSize: 35, fontWeight: 700, fontFamily: FUENTE_TITULO }}>Camioneta 10 pies</div>
        <div style={{ fontSize: 25, color: "#4D5E76", marginTop: 5 }}>1 ayudante</div>
        {t >= S.precio && <div style={{ marginTop: 16, borderTop: "1px solid #DDDCD6", paddingTop: 14 }}>
          <div style={{ fontSize: 42, fontWeight: 700, fontFamily: FUENTE_TITULO }}>US$ 250–330</div>
          <div style={{ fontSize: 23, color: "#4D5E76" }}>Con tarifas de ejemplo</div>
        </div>}
      </div>}
      {t >= S.revisa && <div style={{ marginTop: "auto", display: "grid", gap: 12 }}>
        {pdfListo && <div style={{ borderRadius: 17, padding: "13px 17px", fontSize: 26, fontWeight: 700, background: "#D7F5EA" }}>✓ PDF de cotización listo</div>}
        <div style={{ position: "relative", height: 78, display: "grid", placeItems: "center", borderRadius: 24,
          background: pedidoListo ? verde : COLOR.naranja, fontSize: 34, fontWeight: 700,
          transform: `scale(${1 - pulsoToque * .055})` }}>
          {pedidoListo ? "✓ Camión pedido" : pdfListo ? "Pedir camión" : "Generar PDF"}
          {onda > 0 && onda < 1 && <div style={{ position: "absolute", left: "76%", top: "65%",
            width: 34 + onda * 98, height: 34 + onda * 98, transform: "translate(-50%, -50%)",
            borderRadius: "50%", border: "5px solid white", background: "#FFFFFF55", opacity: 1 - onda }} />}
        </div>
      </div>}
    </div>
  );
};

export const Telefono: React.FC<{ segundo: number }> = ({ segundo: t }) => {
  const inicio = bloque("solucion").inicio_s;
  const alza = ip(t, [inicio, inicio + .52], [0, 1]);
  const visor = t < S.pregunta;
  const titulo = t >= S.pedido ? "Pide el camión"
    : t >= S.pdf ? "Genera el PDF"
    : t >= S.recomienda ? "Revisa tu cotización"
    : t >= S.calcula ? "Calcula la carga"
    : t >= S.pregunta ? "El agente pregunta"
    : t >= S.reconoce ? "Reconoce los objetos"
    : "Fotografía tu mudanza";

  return (
    <AbsoluteFill style={{ fontFamily: FUENTE_TEXTO }}>
      <div style={{ position: "absolute", left: 120, top: 320, width: 850 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 17, color: COLOR.naranja, fontSize: 30, fontWeight: 700 }}>
          <Img src={staticFile("marca/cotiza_carga_icono.svg")} style={{ width: 54, height: 54, borderRadius: 13 }} />
          Cotiza Carga
        </div>
        <div style={{ marginTop: 26, color: crema, fontFamily: FUENTE_TITULO, fontSize: 107, fontWeight: 700, lineHeight: 1.01, letterSpacing: "-.04em" }}>{titulo}</div>
      </div>
      <div style={{ position: "absolute", left: 1160, top: 71 + (1 - alza) * 51, width: W + 28, height: H + 28,
        boxSizing: "border-box", padding: 14, borderRadius: 73, background: "linear-gradient(145deg,#384966,#090F1C)",
        transform: `rotate(${3 * (1 - alza)}deg)`, boxShadow: "0 35px 100px #050B17A8, inset 0 0 0 2px #8491A552" }}>
        <div style={{ position: "relative", width: W, height: H, borderRadius: 59, overflow: "hidden", background: visor ? "#111C30" : crema }}>
          <div style={{ position: "absolute", top: 28, left: 28, right: 28, display: "flex", alignItems: "center", justifyContent: "space-between", color: visor ? crema : marino, fontSize: 22, fontWeight: 700 }}>
            <span>9:41</span><span>▮▮▮</span>
          </div>
          <div style={{ position: "absolute", top: 15, left: W / 2 - 51, width: 102, height: 29, borderRadius: 20, background: "#030509" }} />
          {visor ? <Visor t={t} /> : t < S.calcula ? <Conversacion t={t} /> : <Cotizacion t={t} />}
        </div>
      </div>
    </AbsoluteFill>
  );
};
