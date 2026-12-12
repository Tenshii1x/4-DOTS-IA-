import React from "react";
import { Quaternion, Vector3 } from "three";
import { Bloque, COL } from "./Muebles";
import { mezcla, seg, suave, type V3 } from "./linea";

const vertical = new Vector3(0, 1, 0);

const Forma: React.FC<{ pos: V3; size: V3; color: string }> = ({ pos, size, color }) => (
  <mesh position={pos} scale={size}>
    <sphereGeometry args={[1, 18, 12]} />
    <meshStandardMaterial color={color} roughness={.78} />
  </mesh>
);

const Hueso: React.FC<{ a: V3; b: V3; radio: number; color: string }> = ({ a, b, radio, color }) => {
  const eje = new Vector3(...b).sub(new Vector3(...a));
  const largo = eje.length();
  const giro = new Quaternion().setFromUnitVectors(vertical, eje.normalize());
  return (
    <mesh position={a.map((n, i) => (n + b[i]) / 2) as V3} quaternion={giro}>
      <capsuleGeometry args={[radio, Math.max(.012, largo - radio), 5, 10]} />
      <meshStandardMaterial color={color} roughness={.84} />
    </mesh>
  );
};

export const Sombra: React.FC<{ x: number; z: number; y?: number; ancho: number; fondo: number; opacidad?: number }> =
  ({ x, y = .002, z, ancho, fondo, opacidad = .36 }) => (
    <group position={[x, y, z]} rotation={[-Math.PI / 2, 0, 0]}>
      {[1, .78, .56].map((s, i) => (
        <mesh key={s} position={[0, 0, i * .0003]} scale={[ancho * s, fondo * s, 1]}>
          <circleGeometry args={[1, 32]} />
          <meshBasicMaterial color="#151728" transparent opacity={opacidad / 3} depthWrite={false} />
        </mesh>
      ))}
    </group>
  );

export const Personaje: React.FC<{
  t: number; pos: V3; giro?: number; pasos?: number; marcha?: number; carga?: [V3, V3];
  mira?: number; tension?: number; reloj?: number; oficio?: "cargador" | "ayudante"; celular?: number;
}> = ({ t, pos, giro = 0, pasos = 0, marcha = 0, carga, mira = 0, tension = 0, reloj = 0, oficio, celular = 0 }) => {
  const piel = oficio === "ayudante" ? "#A96847" : COL.piel;
  const camisa = oficio === "cargador" ? "#248277" : oficio === "ayudante" ? "#586B9F" : COL.camisa;
  const fase = pasos * Math.PI * 2;
  const bob = .027 * marcha * (1 - Math.cos(fase * 2));
  const baja = tension * .11;
  const parpadeo = 1 - .92 * Math.max(0, 1 - Math.abs((t + .3) % 3.3 - 1.92) / .09);
  return (
    <>
      <Sombra x={pos[0]} y={pos[1] + .004} z={pos[2]} ancho={.29} fondo={.24} />
      <group position={pos} rotation={[0, giro, 0]}>
        {[-1, 1].map((lado, i) => {
          const onda = Math.sin(fase + i * Math.PI);
          const x = lado * .106;
          const pie: V3 = [x, .065 + marcha * Math.max(0, onda) * .13, marcha * Math.cos(fase + i * Math.PI) * .19];
          const cadera: V3 = [x, .76 + bob - baja, 0];
          const rodilla: V3 = [x, (cadera[1] + pie[1]) / 2, pie[2] / 2 + .035 + baja * .63];
          return (
            <React.Fragment key={lado}>
              <Hueso a={cadera} b={rodilla} radio={.088} color={COL.pantalon} />
              <Hueso a={rodilla} b={pie} radio={.069} color={COL.pantalon} />
              <Forma pos={[x, pie[1] - .004, pie[2] + .056]} size={[.087, .061, .145]} color={COL.negro} />
            </React.Fragment>
          );
        })}
        <group position={[0, bob - baja, 0]}>
          <Forma pos={[0, .8, 0]} size={[.184, .137, .126]} color={COL.pantalon} />
          <Forma pos={[0, 1.02, .03 * tension]} size={[.225, .287, .153]} color={camisa} />
          {oficio && <Bloque pos={[.075, 1.11, .154]} size={[.077, .028, .013]} color="#E3D1B7" />}
          <Hueso a={[0, 1.20, 0]} b={[0, 1.37, .04 * tension]} radio={.068} color={piel} />
          {[-1, 1].map((lado, i) => {
            const hombro: V3 = [lado * .19, 1.17, .036 * tension];
            const manecilla: V3 = [lado * .225, .704, -.17 * marcha * Math.cos(fase + i * Math.PI)];
            const gesto: V3 = lado === -1 ? [-.045, 1.14, .345] : [.075, 1.075, .38];
            const sostiene: V3 = [.16, 1.15, .38];
            const mano = carga?.[i] ?? manecilla.map((n, j) =>
              mezcla(mezcla(n, gesto[j], reloj), lado > 0 ? sostiene[j] : n, celular)) as V3;
            const codo: V3 = [
              lado * (carga ? .253 : .239),
              carga ? mezcla(hombro[1], mano[1], .59) - .12 : mezcla(mezcla(.936, 1.006, reloj), lado > 0 ? 1.015 : .936, celular),
              carga ? mano[2] * .43 : mezcla(mano[2] * .35, .155, reloj),
            ];
            return (
              <React.Fragment key={lado}>
                <Hueso a={hombro} b={codo} radio={.073} color={camisa} />
                <Hueso a={codo} b={mano} radio={.049} color={piel} />
                <Forma pos={mano} size={[.052, .056, .051]} color={piel} />
                {!oficio && lado === 1 && celular > 0 && (
                  <group position={[mano[0], mano[1] + .045, mano[2] + .027]} scale={seg(celular, 0, .32, suave)} rotation={[.28, Math.PI + .24, .045]}>
                    <Bloque size={[.104, .194, .022]} color="#192639" />
                    <Bloque pos={[0, 0, .013]} size={[.087, .173, .003]} color="#9DB4D5" />
                    <Bloque pos={[.031, .063, -.013]} size={[.027, .035, .005]} color="#637694" />
                  </group>
                )}
                {!oficio && lado === -1 && (
                  <group position={[mano[0] - .038, mano[1] - .028, mano[2] - .025]} rotation={[.4, -.45, -1.03 * reloj]}>
                    <Bloque size={[.073, .045, .08]} color="#352640" />
                    <Bloque pos={[0, .025, 0]} size={[.046, .014, .045]} color="#BCE0DE" />
                  </group>
                )}
              </React.Fragment>
            );
          })}
          <group position={[0, 1.43, .035 * tension]} rotation={[.03 + .35 * reloj * (1 - celular) + .29 * celular + .15 * tension, mezcla(mira, .26, celular), -.15 * reloj * (1 - celular)]}>
            <Forma pos={[0, 0, 0]} size={[.158, .188, .143]} color={piel} />
            <Forma pos={[0, .071, -.034]} size={[.169, .134, .142]} color={oficio ? "#322928" : COL.pelo} />
            {!oficio && <Forma pos={[0, -.051, -.115]} size={[.128, .171, .09]} color={COL.pelo} />}
            {oficio && (
              <>
                <Forma pos={[0, .124, -.015]} size={[.17, .087, .15]} color={camisa} />
                <Forma pos={[0, .089, .113]} size={[.14, .021, .103]} color={camisa} />
              </>
            )}
            {[-1, 1].map((lado) => (
              <React.Fragment key={lado}>
                <Forma pos={[lado * .143, -.012, .013]} size={[.03, .048, .028]} color={piel} />
                {!oficio && <Forma pos={[lado * .157, -.046, .03]} size={[.018, .021, .015]} color="#F6BD6A" />}
                <Forma pos={[lado * .057, .015 - .017 * reloj, .133]} size={[.016, .017 * parpadeo, .009]} color="#282332" />
                <Bloque pos={[lado * .058, .051, .132]} rot={[0, 0, lado * (-.07 - .36 * reloj)]} size={[.039, .009, .012]} color={COL.pelo} />
              </React.Fragment>
            ))}
            <Forma pos={[0, -.007, .141]} size={[.024, .032, .027]} color={piel} />
            <Forma pos={[0, -.066, .133]} size={[.031, .007 + .007 * reloj, .009]} color="#79483B" />
          </group>
        </group>
      </group>
    </>
  );
};

export const luciaEn = (t: number) => {
  const avance = seg(t, .24, 2.23, suave);
  const miraCamion = seg(t, 2.3, 3.23, suave);
  const reloj = seg(t, 15.88, 16.65, suave) * (1 - .67 * seg(t, 18.26, 18.9, suave));
  return {
    pos: [mezcla(-1.75, -.61, avance), .063, mezcla(.13, .85, avance)] as V3,
    giro: mezcla(1.01, .31, seg(t, 1.63, 2.32, suave)),
    marcha: Math.sin(avance * Math.PI) * .96,
    pasos: avance * 2.4,
    mira: .72 * miraCamion * (1 - reloj) - .18 * reloj,
    reloj,
  };
};
