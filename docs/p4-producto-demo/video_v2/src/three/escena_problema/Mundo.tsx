import React from "react";
import { BoxGeometry as BoxGeo } from "three";
import { Easing, random } from "remotion";
import { CamionCorte } from "./CamionCorte";
import { Bloque, COL, PersonaP } from "./Muebles";
import { Caja, Lampara, Mesa, Planta, Ropero, Sofa, Television } from "../modelos";
import {
  CAMION_X,
  CAMION_Z,
  GIRO_CAMION,
  PISO_FURGON,
  PISO_Y,
  VIAJES,
  camionZ,
  mezcla,
  mezcla3,
  mundoACamion,
  seg,
  suave,
  type V3,
} from "./linea";

type Tipo = "sofa" | "caja" | "ropero" | "mesa" | "tele";

type Pieza = {
  readonly id: string;
  readonly tipo: Tipo;
  readonly tam?: "chica" | "mediana" | "grande";
  readonly size: V3;
  /** posición en la sala (mundo): x, z y altura de la base */
  readonly sala: { x: number; z: number; base?: number; ry?: number };
  readonly viaje: 0 | 1 | 2;
  readonly lanza: number;
  readonly dur: number;
  /** posición y giro final dentro del furgón (marco del camión, centro de la caja) */
  readonly dest: V3;
  readonly rot: V3;
  /** si cae por la puerta trasera: a dónde termina tirada */
  readonly cae?: { pos: V3; rot: V3 };
};

const P = PISO_FURGON;
// Medidas reales de los modelos [x, alto, z]
const M = {
  sofa: [2.28, 0.83, 0.95] as V3,
  ropero: [1.36, 1.99, 0.68] as V3,
  mesa: [1.45, 0.9, 0.9] as V3,
  tele: [1.2, 1.2, 0.38] as V3,
  chica: [0.35, 0.3, 0.3] as V3,
  mediana: [0.5, 0.4, 0.4] as V3,
  grande: [0.7, 0.55, 0.55] as V3,
};
export const PIEZAS: readonly Pieza[] = [
  // ---- Viaje 1: se va con la mitad, el sofá torcido y dos cajas que se caen
  { id: "sofa", tipo: "sofa", size: M.sofa, sala: { x: -1.4, z: -2.0 }, viaje: 0, lanza: 4.95, dur: 0.95, dest: [-0.3, P + 0.46, 0.0], rot: [0.04, 0.2, 0.16] },
  { id: "c1", tipo: "caja", tam: "grande", size: M.grande, sala: { x: 2.6, z: -0.5, ry: 0.2 }, viaje: 0, lanza: 5.5, dur: 0.7, dest: [0.55, P + 0.275, -0.3], rot: [0, 0.5, 0] },
  { id: "c2", tipo: "caja", tam: "mediana", size: M.mediana, sala: { x: 2.6, z: -0.5, base: 0.55, ry: -0.2 }, viaje: 0, lanza: 6.0, dur: 0.65, dest: [-1.78, P + 0.62, 0.3], rot: [0.5, 0.3, 0.4], cae: { pos: [-2.7, 0.2, 0.7], rot: [0.2, 0.9, 1.45] } },
  { id: "c3", tipo: "caja", tam: "chica", size: M.chica, sala: { x: 2.9, z: 0.9, ry: 0.4 }, viaje: 0, lanza: 6.55, dur: 0.65, dest: [-1.76, P + 0.55, -0.3], rot: [0.3, 0.2, -0.5], cae: { pos: [-2.5, 0.16, -0.55], rot: [1.2, 0.3, 0.2] } },
  // ---- Viaje 2
  { id: "ropero", tipo: "ropero", size: M.ropero, sala: { x: -3.2, z: -0.5, ry: Math.PI / 2 }, viaje: 1, lanza: 9.65, dur: 0.6, dest: [-0.3, P + 0.69, 0.0], rot: [0.0, 0.1, Math.PI / 2] },
  { id: "mesa", tipo: "mesa", size: M.mesa, sala: { x: 0.6, z: 0.3 }, viaje: 1, lanza: 9.9, dur: 0.55, dest: [-0.5, P + 1.5, 0.1], rot: [0.0, 0.6, 0.45] },
  { id: "c4", tipo: "caja", tam: "mediana", size: M.mediana, sala: { x: -2.9, z: 1.6, ry: 0.5 }, viaje: 1, lanza: 10.15, dur: 0.5, dest: [0.5, P + 0.2, 0.2], rot: [0, 0.2, 0] },
  // ---- Viaje 3: se queda en el furgón para la escena interior
  { id: "c5", tipo: "caja", tam: "grande", size: M.grande, sala: { x: 2.3, z: 1.7, ry: -0.3 }, viaje: 2, lanza: 12.45, dur: 0.55, dest: [0.15, P + 0.275, 0.38], rot: [0, 0.35, 0] },
  { id: "c6", tipo: "caja", tam: "mediana", size: M.mediana, sala: { x: 1.2, z: 2.0, ry: 0.1 }, viaje: 2, lanza: 12.62, dur: 0.5, dest: [0.3, P + 0.55 + 0.2, 0.3], rot: [0.14, 0.7, 0.12] },
  { id: "c7", tipo: "caja", tam: "mediana", size: M.mediana, sala: { x: -1.5, z: 2.0, ry: 0.2 }, viaje: 2, lanza: 12.79, dur: 0.5, dest: [-0.45, P + 0.2, -0.42], rot: [0, 0.95, 0] },
  { id: "tele", tipo: "tele", size: M.tele, sala: { x: 1.7, z: -2.1 }, viaje: 2, lanza: 12.96, dur: 0.55, dest: [0.62, P + 0.6, -0.1], rot: [0, -Math.PI / 2, 0.14] },
  { id: "c8", tipo: "caja", tam: "chica", size: M.chica, sala: { x: -0.2, z: 2.1, ry: 0.4 }, viaje: 2, lanza: 13.13, dur: 0.5, dest: [-1.6, P + 0.15, 0.4], rot: [0, 0.2, 0.05] },
];

const Cuerpo: React.FC<{ readonly p: Pieza }> = ({ p }) => (
  // Los modelos tienen el origen en la base; aquí el origen es el centro de la caja envolvente.
  <group position={[0, -p.size[1] / 2, 0]}>
    {p.tipo === "sofa" ? (
      <Sofa />
    ) : p.tipo === "ropero" ? (
      <Ropero />
    ) : p.tipo === "mesa" ? (
      <Mesa />
    ) : p.tipo === "tele" ? (
      <Television />
    ) : (
      <Caja tamano={p.tam ?? "mediana"} />
    )}
  </group>
);

const salaPos = (p: Pieza): V3 => [p.sala.x, PISO_Y + (p.sala.base ?? 0) + p.size[1] / 2, p.sala.z];

// El marco del camión gira π/2 sobre el mundo: un giro en Y del mundo equivale a (ry − π/2) en el marco.
const salaEnCamion = (p: Pieza): { pos: V3; rot: V3 } => ({
  pos: mundoACamion(salaPos(p)),
  rot: [0, (p.sala.ry ?? 0) - GIRO_CAMION, 0],
});

// Una pieza en cualquier momento: en la sala, volando, dentro del furgón o tirada en la calle.
const PiezaViva: React.FC<{ readonly p: Pieza; readonly t: number }> = ({ p, t }) => {
  const salida = VIAJES[p.viaje].s;
  const finCaida = p.cae ? p.lanza + p.dur + 0.6 : Infinity;
  const yaSeFue = salida !== null && t >= salida[1] && !(p.cae && t > finCaida - 0.6);
  if (yaSeFue) return null;

  if (t < p.lanza) {
    // En la sala, esperando. Un leve temblor delata que "algo viene".
    return (
      <group position={salaPos(p)} rotation={[0, p.sala.ry ?? 0, 0]}>
        <Cuerpo p={p} />
      </group>
    );
  }

  const ini = salaEnCamion(p);
  const u = seg(t, p.lanza, p.lanza + p.dur, suave);
  let pos: V3;
  let rot: V3;
  if (p.cae) {
    // Llega a la puerta trasera y se desploma fuera del furgón.
    const v = seg(t, p.lanza + p.dur, p.lanza + p.dur + 0.6);
    const vuelo = mezcla3(ini.pos, p.dest, u);
    vuelo[1] += Math.sin(u * Math.PI) * 1.1;
    const piso = mezcla3(p.dest, p.cae.pos, Easing.in(Easing.quad)(v));
    const rebote = v >= 1 ? Math.max(0, 0.16 * Math.sin(((t - p.lanza - p.dur - 0.6) / 0.4) * Math.PI) * Math.exp(-(t - p.lanza - p.dur - 0.6) * 5)) : 0;
    piso[1] = mezcla(p.dest[1], p.cae.pos[1], Easing.in(Easing.quad)(v)) + rebote;
    pos = v > 0 ? piso : vuelo;
    rot = v > 0 ? mezcla3(p.rot, p.cae.rot, Easing.out(Easing.cubic)(v)) : mezcla3(ini.rot, p.rot, u);
  } else {
    pos = mezcla3(ini.pos, p.dest, u);
    pos[1] += Math.sin(u * Math.PI) * (p.tipo === "sofa" ? 1.5 : 1.0);
    // al aterrizar rebota un poco
    if (u >= 1) {
      const dt = t - (p.lanza + p.dur);
      pos[1] += Math.max(0, 0.1 * Math.sin((dt / 0.3) * Math.PI) * Math.exp(-dt * 6));
    }
    rot = mezcla3(ini.rot, p.rot, u);
    rot[1] += (1 - u) * 1.4 * (random(`giro-${p.id}`) > 0.5 ? 1 : -1);
  }
  return (
    <group position={[CAMION_X, 0, CAMION_Z]} rotation={[0, GIRO_CAMION, 0]}>
      <group position={pos} rotation={rot}>
        <Cuerpo p={p} />
      </group>
    </group>
  );
};

const Sala: React.FC = () => (
  <group>
    <Bloque size={[7.4, 0.1, 5.2]} pos={[0, -.008, 0]} color="#553B35" />
    {Array.from({ length: 14 }, (_, i) => (
      <Bloque key={i} size={[7.4, .008, .362]} pos={[0, .046, -2.413 + i * .371]} color={["#B58362", "#A97755", "#BE906F"][i % 3]} />
    ))}
    <mesh position={[-.9, .062, 1.3]} rotation={[-Math.PI / 2, 0, 0]} scale={[.54, .31, 1]}>
      <circleGeometry args={[1, 32]} />
      <meshBasicMaterial color="#182137" transparent opacity={.32} depthWrite={false} />
    </mesh>
    <Bloque size={[2.8, 0.012, 2.0]} pos={[-0.4, PISO_Y + 0.006, 0.9]} color={COL.alfombra} />
    <Bloque size={[7.4, 2.6, 0.14]} pos={[0, 1.35, -2.6]} color={COL.pared} />
    <Bloque size={[0.14, 2.6, 5.2]} pos={[-3.7, 1.35, 0]} color={COL.paredSombra} />
    <Bloque size={[7.4, 0.12, 0.2]} pos={[0, 0.06, -2.5]} color={COL.paredSombra} />
    <Bloque size={[1.5, 1.1, 0.05]} pos={[-0.3, 1.6, -2.52]} color="#9CC3F0" />
    <Bloque size={[1.6, 0.06, 0.08]} pos={[-0.3, 1.04, -2.5]} color={COL.paredSombra} />
    <Bloque size={[0.04, 1.1, 0.08]} pos={[-0.3, 1.6, -2.5]} color={COL.paredSombra} />
    <Bloque size={[.86, .61, .05]} pos={[1.7, 1.9, -2.52]} color="#694734" />
    <Bloque size={[.74, .49, .015]} pos={[1.7, 1.9, -2.486]} color="#E7B98D" />
    <Bloque size={[.31, .26, .012]} pos={[1.77, 1.88, -2.476]} rot={[0, 0, -.25]} color="#AD623E" />
    <group position={[-3.3, PISO_Y, -2.2]}>
      <Planta />
    </group>
    <group position={[3.2, PISO_Y, -2.2]}>
      <Lampara />
    </group>
  </group>
);

const Calle: React.FC = () => (
  <group>
    <Bloque size={[40, 0.1, 80]} pos={[0, -0.12, 0]} color="#15233F" />
    {/* carril del camión */}
    <Bloque size={[3.2, 0.02, 80]} pos={[CAMION_X, -0.06, 0]} color="#0F1A32" />
    <Bloque size={[0.14, 0.02, 80]} pos={[CAMION_X - 1.62, -0.05, 0]} color="#27375C" />
    <Bloque size={[0.14, 0.02, 80]} pos={[CAMION_X + 1.62, -0.05, 0]} color="#27375C" />
    {/* banqueta */}
    <Bloque size={[1.4, 0.1, 40]} pos={[3.9, -0.02, 0]} color="#243556" />
  </group>
);

const Vacio: React.FC<{ readonly centro: V3; readonly size: V3; readonly t: number; readonly inicio: number }> = ({
  centro,
  size,
  t,
  inicio,
}) => {
  const a = seg(t, inicio, inicio + 0.7, Easing.out(Easing.cubic));
  if (a <= 0) return null;
  const pulso = 0.15 + Math.sin((t - inicio) * 4.2) * 0.04;
  const s = mezcla(0.6, 1, a);
  return (
    <group position={centro} scale={[s, s, s]}>
      <mesh>
        <boxGeometry args={size} />
        <meshBasicMaterial color="#E5484D" transparent opacity={pulso * a} depthWrite={false} />
      </mesh>
      <lineSegments>
        <edgesGeometry args={[new BoxGeo(...size)]} />
        <lineBasicMaterial color="#FF6B70" transparent opacity={a} />
      </lineSegments>
    </group>
  );
};

// Volúmenes vacíos del furgón (marco del camión).
export const VACIOS: readonly { centro: V3; size: V3; inicio: number }[] = [
  { centro: [-0.95, P + 0.85, 0], size: [1.3, 1.1, 1.38], inicio: 14.0 },
  { centro: [-0.55, P + 1.37, 0], size: [2.6, 0.28, 1.38], inicio: 14.55 },
  { centro: [-1.55, P + 0.25, 0.0], size: [0.55, 0.45, 1.38], inicio: 15.2 },
];

const Persona: React.FC<{ readonly t: number }> = ({ t }) => (
  <group position={[-0.9, PISO_Y, 1.3]} rotation={[0, 0.7, 0]}>
    <PersonaP t={t} />
  </group>
);

export const Mundo: React.FC<{ readonly t: number }> = ({ t }) => {
  const z = camionZ(t);
  return (
    <>
      <color attach="background" args={["#161B2D"]} />
      <fog attach="fog" args={["#161B2D", 24, 52]} />
      <ambientLight color="#FFDBC0" intensity={0.49} />
      <directionalLight color="#FFAF6C" position={[-4, 5, 4]} intensity={2.8} />
      <directionalLight color="#7B9FDA" position={[8, 3, -5]} intensity={1.15} />
      <pointLight color="#FF9B5C" position={[2.65, 2.2, -1.95]} distance={7} intensity={8} />
      <Calle />
      <Sala />
      <Persona t={t} />
      {/* sombra de contacto del camión + camión chico */}
      <group position={[CAMION_X, 0, z]} rotation={[0, GIRO_CAMION, 0]}>
        <mesh position={[-0.2, 0.005, 0]} rotation={[-Math.PI / 2, 0, 0]}>
          <planeGeometry args={[3.3, 1.2]} />
          <meshBasicMaterial color="#050A16" transparent opacity={0.35} />
        </mesh>
        <CamionCorte />
        {VACIOS.map((v, i) => (
          <Vacio key={i} {...v} t={t} />
        ))}
      </group>
      {/* piezas de la mudanza */}
      <group position={[0, 0, 0]}>
        <CargamentoMundo t={t} />
      </group>
    </>
  );
};

// Las piezas sobre el camión van en su propio marco (se desplazan con la Z del camión).
const CargamentoMundo: React.FC<{ readonly t: number }> = ({ t }) => {
  const z = camionZ(t);
  const enCamion = (p: Pieza) => t >= p.lanza && !(p.cae && t > p.lanza + p.dur);
  const enSala = PIEZAS.filter((p) => t < p.lanza);
  const sobre = PIEZAS.filter(enCamion);
  const tiradas = PIEZAS.filter((p) => p.cae && t > p.lanza + p.dur);
  return (
    <>
      {enSala.map((p) => (
        <PiezaViva key={p.id} p={p} t={t} />
      ))}
      <group position={[0, 0, z - CAMION_Z]}>
        {sobre.map((p) => (
          <PiezaViva key={p.id} p={p} t={t} />
        ))}
      </group>
      {tiradas.map((p) => (
        <PiezaViva key={p.id} p={p} t={t} />
      ))}
    </>
  );
};

