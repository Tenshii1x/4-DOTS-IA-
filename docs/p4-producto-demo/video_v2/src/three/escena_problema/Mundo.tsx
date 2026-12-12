import React from "react";
import { Easing } from "remotion";
import { CamionCorte } from "./CamionCorte";
import { Bloque } from "./Muebles";
import { Caja, Planta, Sofa } from "../modelos";
import { Personaje, Sombra, luciaEn } from "./Personajes";
import { Sala } from "./Sala";
import { CAMION_X, CORTES, PISO_FURGON as P, TRASERA, camionZ, mezcla, seg, suave, type V3 } from "./linea";

const Calle: React.FC = () => (
  <group>
    <Bloque size={[70, .1, 90]} pos={[0, -.051, 0]} color="#394354" />
    <Bloque size={[2.15, .087, 48]} pos={[3.39, -.023, 0]} color="#8C8D8B" />
    <Bloque size={[.095, .051, 48]} pos={[4.45, .003, 0]} color="#A5A4A0" />
    {Array.from({ length: 22 }, (_, i) => (
      <React.Fragment key={i}>
        <Bloque size={[2.04, .004, .015]} pos={[3.39, .023, i * 1.25 - 13]} color="#676C75" />
        <Bloque size={[.057, .004, .7]} pos={[7.53, .001, i * 1.95 - 20]} color="#B4A690" />
      </React.Fragment>
    ))}
    <Bloque size={[4.09, 3.15, 10]} pos={[1.29, 1.575, -.1]} color="#697787" />
    <Bloque size={[.096, .155, 10.15]} pos={[3.386, 3.07, -.1]} color="#9A9B9C" />
    {[-3.6, .1, 3.74].map((z) => (
      <group key={z} position={[3.346, 1.92, z]}>
        <Bloque size={[.074, 1.33, 1.26]} color="#4D596D" />
        <Bloque size={[.077, 1.177, 1.09]} pos={[.013, 0, 0]} color={z > 0 ? "#B39377" : "#6E859B"} />
        <Bloque size={[.11, .049, 1.27]} pos={[.028, -.63, 0]} color="#A4A5A5" />
        <Bloque size={[.1, 1.22, .046]} pos={[.028, 0, 0]} color="#777982" />
      </group>
    ))}
    <Bloque size={[.1, 2.22, .96]} pos={[3.394, 1.13, 1.96]} color="#434B5C" />
    <Bloque size={[.11, .095, 1.08]} pos={[3.48, .065, 1.96]} color="#A39D92" />
    <Bloque size={[.04, .9, .15]} pos={[3.453, 1.56, 1.96]} color="#6F7F95" />
    <Bloque size={[.11, .19, .16]} pos={[3.47, 1.93, 2.7]} color="#CAC09A" />
    <pointLight color="#FFD19F" position={[3.64, 1.94, 2.7]} intensity={2.3} distance={2.14} />
    <Bloque size={[.03, .048, .155]} pos={[3.461, 1.08, 2.27]} color="#BEB2A2" />
    <Planta position={[3.79, .022, .98]} scale={.89} />
    <Planta position={[3.83, .022, 3.92]} scale={.67} />
  </group>
);

const Carga: React.FC<{ t: number }> = ({ t }) => {
  const final = t >= CORTES.tercero;
  const primerViaje = t >= CORTES.sofa && t < CORTES.regreso;
  if (!primerViaje && !final) return null;
  return (
    <>
      <Caja position={[.50, P, -.33]} rotation={[0, .22, 0]} tamano="grande" />
      <Caja position={[.39, P + .562, -.33]} rotation={[0, -.23, 0]} tamano="mediana" />
      <Caja position={[-.44, P, .39]} tamano="mediana" rotation={[0, -.25, 0]} />
      <Caja position={[-1.09, P, -.35]} tamano="grande" rotation={[0, .24, 0]} />
      {final && <Caja position={[-1.07, P + .562, -.34]} tamano="chica" rotation={[0, -.31, 0]} />}
      {t >= 15.225 && <Caja position={[-1.54, P, .38]} rotation={[0, .27, 0]} />}
      {primerViaje && <Caja position={[-1.41, P, .36]} tamano="mediana" rotation={[0, .12, 0]} />}
    </>
  );
};

const Vacio: React.FC<{ base: V3; size: V3; avance: number }> = ({ base, size, avance }) => (
  <group position={base}>
    <mesh position={[0, .003, 0]} rotation={[-Math.PI / 2, 0, 0]}>
      <planeGeometry args={[size[0], size[2]]} />
      <meshBasicMaterial color="#FF887E" transparent opacity={.58 * avance} depthWrite={false} />
    </mesh>
    <group position={[0, size[1] * avance / 2, 0]} scale={[1, avance, 1]}>
    {size.flatMap((largo, eje) => [-1, 1].flatMap((a) => [-1, 1].map((b) => {
      const pos: V3 = [0, 0, 0];
      const grosor: V3 = [.018, .018, .018];
      grosor[eje] = largo;
      pos[(eje + 1) % 3] = a * size[(eje + 1) % 3] / 2;
      pos[(eje + 2) % 3] = b * size[(eje + 2) % 3] / 2;
      return <mesh key={`${eje}/${a}/${b}`} position={pos}>
        <boxGeometry args={grosor} />
        <meshBasicMaterial color="#FF887E" />
      </mesh>;
    })))}
    </group>
  </group>
);

// Cada base coincide con una superficie que realmente puede recibir carga.
const Huecos: React.FC<{ avance: number }> = ({ avance }) => (
  <>
    <Vacio base={[-.96, P + .003, .37]} size={[.36, .32, .32]} avance={avance} />
    <Vacio base={[-.44, P + .414, .39]} size={[.35, .32, .29]} avance={avance} />
  </>
);

const ManiobraSofa: React.FC<{ t: number }> = ({ t }) => {
  const empuja = seg(t, 5.26, 5.92, suave);
  const retira = seg(t, 6.10, 6.48, suave);
  const aparta = seg(t, 6.39, 7.12, suave);
  const baja = seg(t, 6.89, 7.12, suave);
  const x = mezcla(CAMION_X, 4.82, aparta);
  const z = 2.59 - .23 * empuja + .65 * retira + .55 * aparta;
  const y = .585 * (1 - baja) + .033 * baja;
  const giro = -.095 * Math.sin(Math.PI * empuja) + 1.09 * aparta;
  return (
    <>
      <Sombra x={x} z={z} y={.033} ancho={1.233} fondo={.5} />
      <Sofa position={[x, y, z]} rotation={[0, giro, 0]} />
      {t < CORTES.caja && [-1, 1].map((lado) => {
        const caminar = Math.sin(Math.PI * aparta) + .4 * Math.sin(Math.PI * empuja);
        return (
          <Personaje key={lado} t={t} pos={[x + lado * 1.39 * Math.cos(giro), x + lado * 1.39 * Math.cos(giro) < 4.4 ? .022 : 0, z + .13 - lado * 1.39 * Math.sin(giro)]}
            giro={giro - lado * Math.PI / 2} tension={.6 + baja * .39} pasos={empuja * .75 + retira * .68 + aparta * 2.3} marcha={caminar * .42}
            carga={[[-.18, 1.02 - .36 * baja, .25], [.18, 1.00 - .36 * baja, .25]]} oficio={lado > 0 ? "cargador" : "ayudante"} />
        );
      })}
    </>
  );
};

const Entrega: React.FC<{ t: number }> = ({ t }) => {
  const avanza = seg(t, CORTES.caja, 8.55, suave);
  const deja = seg(t, 8.55, 9.08, suave);
  const repliega = seg(t, 9.08, 9.56, suave);
  const suelta = seg(t, 9.08, 9.50, suave);
  const x = CAMION_X + .22;
  const z = mezcla(3.37, 2.39, avanza) + .62 * repliega;
  const altura = mezcla(.78, P, deja);
  const cajaZ = mezcla(z - .46, TRASERA + .074, deja);
  return (
    <>
      <Personaje t={t} pos={[x + .32 * repliega, 0, z]} giro={Math.PI - .7 * repliega} oficio="cargador"
        marcha={Math.sin(avanza * Math.PI) * .9 + Math.sin(repliega * Math.PI) * .54} pasos={avanza * 2.6 + repliega * .7}
        mira={-.13} tension={.33 * deja * (1 - repliega)}
        carga={[-1, 1].map(lado => [lado * (.245 + .06 * Math.sin(Math.PI * suelta)), mezcla(altura + .18, .704, suelta), mezcla(z - cajaZ, 0, suelta)]) as [V3, V3]} />
      {t < CORTES.caida && <Caja position={[x, altura, cajaZ]} />}
    </>
  );
};

const UltimoAjuste: React.FC<{ t: number }> = ({ t }) => {
  const acomoda = seg(t, CORTES.ajuste + .043, 15.225, suave);
  const suelta = seg(t, 15.225, 15.35, suave);
  const z = mezcla(1.91, 1.54, acomoda);
  const y = mezcla(.685, P, acomoda);
  const giro = .27 * acomoda + .43 * (1 - acomoda);
  return (
    <>
      {t < 15.225 && <Caja position={[CAMION_X + .38, y, z]} rotation={[0, Math.PI / 2 + giro, 0]} />}
      <Personaje t={t} pos={[CAMION_X + .39, 0, 2.27 + .13 * suelta]} giro={Math.PI} oficio="cargador"
        tension={.45 * acomoda * (1 - suelta)} mira={-.16}
        carga={[[-.246, y + .28 - .05 * suelta, 2.30 - z - .24 * suelta], [.246, y + .24 - .05 * suelta, 2.30 - z - .24 * suelta]]} />
    </>
  );
};

const Derrumbe: React.FC<{ t: number }> = ({ t }) => {
  const inicio = 9.53;
  const punta = seg(t, CORTES.caida, inicio, Easing.in(Easing.quad));
  const dt = Math.max(0, t - inicio);
  const altoInicial = P + .215;
  const g = 9.8;
  const dtSuelo = Math.sqrt(2 * (altoInicial - .205) / g);
  const aire = Math.min(dt, dtSuelo);
  const despues = Math.max(0, dt - dtSuelo);
  const rebote = Math.max(0, .86 * despues - g * despues * despues / 2);
  const angulo = .36 * punta + (Math.PI / 2 - .36) * seg(dt, 0, dtSuelo, Easing.out(Easing.quad));
  const apoyo = P + .2 + .015 * punta;
  const y = dt > 0 ? altoInicial - g * aire * aire / 2 + rebote : apoyo;
  const x = CAMION_X + .22;
  const z = TRASERA + .074 + .15 * punta + 1.01 * aire + .135 * seg(despues, 0, .27, Easing.out(Easing.quad));
  return (
    <>
      <Sombra x={x} z={z} ancho={.35 + y * .19} fondo={.285 + y * .12} opacidad={.44 - y * .25} />
      <group position={[x, y, z]} rotation={[angulo, -.12 * punta, 0]}>
        <Caja position={[0, -.2, 0]} />
      </group>
    </>
  );
};

export const Mundo: React.FC<{ t: number; huecos: number; celular: number }> = ({ t, huecos, celular }) => {
  const sala = t < CORTES.llegada || (t >= CORTES.reloj && t < CORTES.interior);
  const interior = t >= CORTES.interior;
  const z = interior ? 0 : camionZ(t);
  const puerta = t < CORTES.sofa
    ? 2.97 * seg(t, 4.92, CORTES.sofa, suave)
    : 2.97 * (1 - seg(t, 10.41, 10.75, suave)) + 2.97 * seg(t, 14.65, CORTES.ajuste, suave);
  return (
    <>
      <color attach="background" args={[sala ? "#5C4447" : "#536482"]} />
      <fog attach="fog" args={[sala ? "#5C4447" : "#536482", 14, 34]} />
      <ambientLight color={sala ? "#FFE4CD" : "#C9DBFF"} intensity={sala ? .72 : interior ? .32 : .96} />
      <directionalLight color={sala ? "#FFD0A7" : "#CADCFF"} position={[7, 6, 4]} intensity={sala ? 2.15 : interior ? .65 : 2.13} />
      <directionalLight color={sala ? "#FFAE73" : "#879ED6"} position={[-5, 2, -2]} intensity={interior ? .38 : .83} />
      {sala ? (
        <>
          <Sala despues={t >= CORTES.reloj} />
          <Personaje t={t} {...luciaEn(t)} celular={suave(celular)} />
        </>
      ) : (
        <>
          {!interior && <Calle />}
          <Sombra x={CAMION_X} z={z + .16} ancho={.99} fondo={2.18} opacidad={.76} />
          <group position={[CAMION_X, 0, z]} rotation={[0, Math.PI / 2, 0]}>
            {interior && <pointLight color="#FFDEAD" position={[-.97, 1.92, 0]} intensity={3.15} distance={3.1} />}
            <CamionCorte puerta={interior ? 2.97 : puerta} rodar={z / .27} freno={(t > 4.69 && t < 5.15) || (t > 10.35 && t < 10.68)}>
              <Carga t={interior ? CORTES.partida : t} />
              {interior && huecos > 0 && <Huecos avance={suave(huecos)} />}
            </CamionCorte>
          </group>
          {((t >= CORTES.sofa && t < CORTES.caja) || (t >= CORTES.tercero && t < CORTES.reloj)) && <ManiobraSofa t={t} />}
          {t >= CORTES.caja && t < 10.4 && <Entrega t={t} />}
          {t >= CORTES.ajuste && t < CORTES.reloj && <UltimoAjuste t={t} />}
          {t >= CORTES.caida && t < CORTES.regreso && <Derrumbe t={t} />}
          {t >= CORTES.sofa && t < CORTES.tercero && (
            <>
              <Caja position={[3.92, .022, 4.41]} tamano="grande" />
              <Caja position={[3.96, .022, 4.94]} rotation={[0, -.34, 0]} tamano="chica" />
              {t < CORTES.regreso && <Caja position={[3.92, .584, 4.41]} rotation={[0, .18, 0]} tamano="chica" />}
            </>
          )}
        </>
      )}
    </>
  );
};
