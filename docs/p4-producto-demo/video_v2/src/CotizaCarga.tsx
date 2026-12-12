import { Audio } from "@remotion/media";
import React from "react";
import { AbsoluteFill, Sequence, staticFile, useVideoConfig } from "remotion";

import { bloque, duracionFrames, inicioFrames } from "./contenido";
import { Cierre } from "./escenas/Cierre";
import { Impacto } from "./escenas/Impacto";
import { Problema } from "./escenas/Problema";
import { Recorrido, type InfoRecorrido } from "./escenas/Recorrido";
import { Solucion } from "./escenas/Solucion";
import { PasoDeEscena } from "./escenas/comunes";
import { COLOR } from "./tema";


export type PropsVideo = { readonly recorrido: InfoRecorrido };

const BLOQUES = ["problema", "solucion", "recorrido", "impacto", "cierre"] as const;

export const CotizaCarga: React.FC<PropsVideo> = ({ recorrido }) => {
  const { fps } = useVideoConfig();
  const escenas = [<Problema />, <Solucion />, <Recorrido recorrido={recorrido} />, <Impacto />, <Cierre />];

  return (
    <AbsoluteFill style={{ backgroundColor: COLOR.marinoProfundo }}>
      {BLOQUES.map((id, i) => {
        const b = bloque(id);
        return (
          <Sequence key={id} name={b.titulo} from={inicioFrames(b, fps)} durationInFrames={duracionFrames(b, fps)}>
            {escenas[i]}
          </Sequence>
        );
      })}
      {BLOQUES.slice(2).map((id) => (
        <PasoDeEscena key={id} corte={inicioFrames(bloque(id), fps)} />
      ))}
      <Audio name="Voz" src={staticFile("voz.mp3")} />
    </AbsoluteFill>
  );
};

