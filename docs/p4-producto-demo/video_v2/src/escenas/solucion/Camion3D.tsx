import { ThreeCanvas } from "@remotion/three";
import React, { useLayoutEffect } from "react";
import { useThree } from "@react-three/fiber";
import { AbsoluteFill, interpolate, spring, useVideoConfig } from "remotion";
import { Luces } from "../../three/Piezas";
import { Sombra } from "../../three/escena_problema/Personajes";
import { CASO } from "../../contenido/casoSolucion";
import { SOLUCION as S } from "../../contenido/sincronia";
import { COLOR, FUENTE_TEXTO, FUENTE_TITULO } from "../../tema";
import { MEDIDA, Mueble, Tipo } from "./Muebles";
import { ip } from "./util";

type V3 = [number, number, number];

// Interior del furgón (m): largo en x, ancho en z, alto en y. Origen = centro del piso.
export const INT = { largo: 3.05, ancho: 1.9, alto: 1.85 };
const X0 = -INT.largo / 2;
const X1 = INT.largo / 2;
const Z0 = -INT.ancho / 2;
const Z1 = INT.ancho / 2;

// giro: 0 = el frente mira a +z (hacia la cámara); 1 = girado 90° (el ancho del modelo queda a lo largo de z).
type Item = { tipo: Tipo; giro: 0 | 1; size: V3; x: number; y: number; z: number; t: number };

// Se define por la esquina (x0, z0) y la base y; el tamaño sale de MEDIDA. Así no se cruzan (verificado abajo).
const pon = (tipo: Tipo, x0: number, z0: number, y: number, t: number, giro: 0 | 1 = 0): Item => {
  const [w, h, d] = MEDIDA[tipo];
  const size: V3 = giro ? [d, h, w] : [w, h, d];
  return { tipo, giro, size, x: x0 + size[0] / 2, z: z0 + size[2] / 2, y, t };
};

const FILAS_X = [-1.35, -.79, -.23];

export const ITEMS: Item[] = [
  pon("sofa", -1.39, -.90, 0, 0),
  pon("lampara", 1.01, -.65, 0, 1),
  ...FILAS_X.map((x, i) => pon("caja", x, .34, 0, 2 + i)),
  ...FILAS_X.map((x, i) => pon("caja", x, .34, MEDIDA.caja[1], 5 + i)),
];

// Verifica los límites del furgón y las intersecciones entre piezas.
const cruza = (a: Item, b: Item) =>
  Math.abs(a.x - b.x) < (a.size[0] + b.size[0]) / 2 - 1e-6 &&
  Math.abs(a.z - b.z) < (a.size[2] + b.size[2]) / 2 - 1e-6 &&
  a.y < b.y + b.size[1] - 1e-6 &&
  b.y < a.y + a.size[1] - 1e-6;
if (ITEMS.length !== CASO.piezas) throw new Error("El plan no coincide con el inventario confirmado");
ITEMS.forEach((a, i) => {
  if (a.x - a.size[0] / 2 < X0 - 1e-6 || a.x + a.size[0] / 2 > X1 + 1e-6 || a.z - a.size[2] / 2 < Z0 - 1e-6 || a.z + a.size[2] / 2 > Z1 + 1e-6 || a.y + a.size[1] > INT.alto) {
    throw new Error(`Pieza ${i} (${a.tipo}) fuera del furgón`);
  }
  ITEMS.slice(i + 1).forEach((b, j) => {
    if (cruza(a, b)) throw new Error(`Piezas ${i} (${a.tipo}) y ${i + 1 + j} (${b.tipo}) se cruzan`);
  });
});

const ACOMODO = .16;
const PASO = (S.cargaLista - S.armado - ACOMODO) / (ITEMS.length - 1);
const inicioPieza = (it: Item) => S.armado + it.t * PASO;

const Rueda: React.FC<{ readonly p: V3 }> = ({ p }) => (
  <group position={p}>
    <Sombra x={0} y={-.398} z={0} ancho={.39} fondo={.18} opacidad={.65} />
    <mesh rotation={[Math.PI / 2, 0, 0]}>
      <cylinderGeometry args={[0.4, 0.4, 0.3, 14]} />
      <meshStandardMaterial color="#0B1222" flatShading roughness={0.9} />
    </mesh>
    <mesh rotation={[Math.PI / 2, 0, 0]} position={[0, 0, p[2] > 0 ? 0.04 : -0.04]}>
      <cylinderGeometry args={[0.2, 0.2, 0.3, 10]} />
      <meshStandardMaterial color="#A9B1C3" flatShading />
    </mesh>
  </group>
);

const Bloque: React.FC<{ readonly s: V3; readonly p: V3; readonly c: string }> = ({ s, p, c }) => (
  <mesh position={p}>
    <boxGeometry args={s} />
    <meshStandardMaterial color={c} flatShading roughness={0.85} />
  </mesh>
);

// El marco del corte coincide con la altura interior del furgón.
const ALTO_V = INT.alto;

// Camión en corte: sin pared del lado de la cámara ni techo, para ver cómo se acomoda la carga.
const CamionCorte: React.FC = () => (
  <group>
    <Bloque s={[INT.largo + 0.16, 0.14, INT.ancho + 0.16]} p={[0, -0.07, 0]} c="#E6E0D2" />
    <Bloque s={[INT.largo + 0.16, 0.05, 0.05]} p={[0, -0.02, Z1 + 0.08]} c={COLOR.naranja} />
    {/* pared del fondo (lado -z) y pared del frente (+x) */}
    <Bloque s={[INT.largo + 0.16, ALTO_V, 0.08]} p={[0, ALTO_V / 2, Z0 - 0.04]} c="#F4F1EA" />
    <Bloque s={[0.08, ALTO_V, INT.ancho]} p={[X1 + 0.04, ALTO_V / 2, 0]} c="#D9D1BF" />
    {/* líneas de piso en la pared del fondo (marco naranja) */}
    <Bloque s={[INT.largo + 0.16, 0.06, 0.1]} p={[0, ALTO_V, Z0 - 0.04]} c={COLOR.naranja} />
    <Bloque s={[0.06, 0.06, INT.ancho]} p={[X1 + 0.04, ALTO_V, 0]} c={COLOR.naranja} />
    <Bloque s={[0.07, ALTO_V, 0.07]} p={[X0 - 0.03, ALTO_V / 2, Z1 + 0.02]} c={COLOR.naranja} />
    <Bloque s={[0.07, ALTO_V, 0.07]} p={[X0 - 0.03, ALTO_V / 2, Z0 - 0.02]} c={COLOR.naranja} />
    <Bloque s={[INT.largo + 0.16, 0.06, 0.06]} p={[0, ALTO_V, Z1 + 0.02]} c={COLOR.naranja} />
    <Bloque s={[0.06, 0.06, INT.ancho]} p={[X0 - 0.03, ALTO_V, 0]} c={COLOR.naranja} />
    {/* chasis y cabina */}
    <Bloque s={[INT.largo + 1.5, 0.22, 1.5]} p={[0.55, -0.25, 0]} c="#26324D" />
    <Bloque s={[1.25, 1.5, 2.0]} p={[X1 + 0.8, 0.75 - 0.14, 0]} c={COLOR.naranja} />
    <Bloque s={[0.5, 0.62, 1.85]} p={[X1 + 1.25, 1.1, 0]} c="#2B3E66" />
    <Bloque s={[0.6, 0.5, 0.04]} p={[X1 + 0.75, 1.0, Z1 + 0.0]} c="#9DB7FF" />
    <Bloque s={[0.08, 0.22, 1.5]} p={[X1 + 1.45, 0.05, 0]} c="#FFD9A8" />
    <Rueda p={[-.91, -0.5, 1.0]} />
    <Rueda p={[-.91, -0.5, -1.0]} />
    <Rueda p={[X1 + 0.75, -0.5, 1.0]} />
    <Rueda p={[X1 + 0.75, -0.5, -1.0]} />
    {/* suelo */}
    <mesh position={[0.5, -.95, 0]}>
      <cylinderGeometry args={[4.6, 4.6, 0.1, 64]} />
      <meshStandardMaterial color="#1B2D52" flatShading roughness={1} />
    </mesh>
  </group>
);

const Pieza: React.FC<{ readonly it: Item; readonly s: number }> = ({ it, s }) => {
  const inicio = inicioPieza(it);
  if (s < inicio) return null;
  const escala = ip(s, [inicio, inicio + ACOMODO], [.70, 1]);
  // Cada pieza se acomoda dentro del volumen reservado para su posición final.
  return (
    <>
      {it.y === 0 && <Sombra x={it.x} y={.003} z={it.z} ancho={it.size[0] * .53} fondo={it.size[2] * .54} opacidad={.63} />}
      <group position={[it.x, it.y, it.z]} scale={[escala, it.y === 0 ? escala : 1, escala]} rotation={[0, it.giro ? -Math.PI / 2 : 0, 0]}>
        <Mueble tipo={it.tipo} />
      </group>
    </>
  );
};

export const Camion3D: React.FC<{ readonly segundo: number }> = ({ segundo: s }) => {
  const { fps, width, height } = useVideoConfig();
  const orbita = ip(s, [S.armado, S.unViaje + 1.8], [0, 1]);
  const camX = -4.45 + orbita * 1.6;
  const camZ = 8.55 - orbita * .35;
  const asentadas = s >= S.cargaLista ? ITEMS.length : ITEMS.filter((it) => s >= inicioPieza(it) + ACOMODO).length;
  const sello = spring({ frame: Math.floor((s - S.cargaLista) * fps), fps, config: { damping: 16, mass: .9 } });

  return (
    <AbsoluteFill>
      <ThreeCanvas width={width} height={height} camera={{ position: [camX, 4.4, camZ], fov: 39, near: .1, far: 80 }}>
        <Luces />
        <CamLook x={camX} z={camZ} />
        <CamionCorte />
        {ITEMS.map((it, i) => <Pieza key={i} it={it} s={s} />)}
      </ThreeCanvas>
      <div style={{ position: "absolute", left: 122, top: 108 }}>
        <div style={{ fontFamily: FUENTE_TEXTO, color: COLOR.naranja, fontSize: 23, fontWeight: 700, letterSpacing: ".16em" }}>PLAN DE CARGA</div>
        <div style={{ fontFamily: FUENTE_TITULO, fontSize: 85, fontWeight: 700, marginTop: 12, color: COLOR.crema }}>{s >= S.unViaje ? "1 solo viaje" : "Camioneta 10 pies"}</div>
      </div>
      <div style={{ position: "absolute", left: 122, bottom: 89, width: 510, color: COLOR.crema, fontFamily: FUENTE_TEXTO }}>
        <div style={{ display: "flex", justifyContent: "space-between", fontSize: 28, fontWeight: 600 }}>
        <span>Piezas acomodadas</span><span style={{ color: "#2EE6A6", fontVariantNumeric: "tabular-nums" }}>{asentadas} / {ITEMS.length}</span>
        </div>
        <div style={{ marginTop: 15, height: 7, background: "#495772", borderRadius: 5 }}>
          <div style={{ width: `${100 * asentadas / ITEMS.length}%`, background: "#2EE6A6", height: 7, borderRadius: 5 }} />
        </div>
      </div>
      {s >= S.cargaLista ? (
        <div style={{
          position: "absolute", top: 124, right: 128, width: 92, height: 92, display: "grid", placeItems: "center",
          border: "2px solid #2EE6A6", borderRadius: 50, color: "#2EE6A6", background: "#13213C",
          fontFamily: FUENTE_TITULO, fontSize: 52, transform: `scale(${interpolate(sello, [0, 1], [.5, 1])})`, opacity: sello,
        }}>✓</div>
      ) : null}
    </AbsoluteFill>
  );
};

const CamLook: React.FC<{ readonly x: number; readonly z: number }> = ({ x, z }) => {
  const camera = useThree((state) => state.camera);
  useLayoutEffect(() => {
    camera.position.set(x, 4.4, z);
    camera.lookAt(.45, .65, 0);
    camera.updateMatrixWorld();
  }, [camera, x, z]);
  return null;
};

