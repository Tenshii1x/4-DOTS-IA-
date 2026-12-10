import { Audio } from "@remotion/media";
import React from "react";
import { AbsoluteFill, interpolate, Sequence, staticFile, useVideoConfig } from "remotion";
import { z } from "zod";
import { bloque, contenido, duracionFrames, existe, inicioFrames } from "./contenido";
import { Cierre } from "./escenas/Cierre";
import { Impacto } from "./escenas/Impacto";
import { Problema } from "./escenas/Problema";
import { Recorrido, type InfoRecorrido } from "./escenas/Recorrido";
import { Solucion } from "./escenas/Solucion";
import { Subtitulos } from "./escenas/Subtitulos";
import { COLOR, FUNDIDO } from "./tema";

export const esquemaVideo = z.object({
  mostrarSubtitulos: z.boolean(),
  volumenMusica: z.number().min(0).max(1),
});

export type PropsVideo = z.infer<typeof esquemaVideo> & {
  readonly recorrido: InfoRecorrido;
};

// Cada bloque empieza en su inicio_s y dura (fin_s - inicio_s); se alarga FUNDIDO frames
// para quedar debajo mientras el bloque siguiente aparece encima. Así los tiempos de la
// voz y de los subtítulos siguen siendo absolutos.
export const CotizaCarga: React.FC<PropsVideo> = ({ mostrarSubtitulos, volumenMusica, recorrido }) => {
  const { fps, durationInFrames } = useVideoConfig();
  const problema = bloque("problema");
  const solucion = bloque("solucion");
  const bRecorrido = bloque("recorrido");
  const impacto = bloque("impacto");
  const cierre = bloque("cierre");
  const hayVoz = existe("voz.mp3");
  const hayMusica = existe("musica.mp3");

  return (
    <AbsoluteFill style={{ backgroundColor: COLOR.marino }}>
      <Sequence
        name="Problema"
        from={inicioFrames(problema, fps)}
        durationInFrames={duracionFrames(problema, fps) + FUNDIDO}
        premountFor={fps}
      >
        <Problema fundido={0} />
      </Sequence>
      <Sequence
        name="Solución"
        from={inicioFrames(solucion, fps)}
        durationInFrames={duracionFrames(solucion, fps) + FUNDIDO}
        premountFor={fps}
      >
        <Solucion fundido={FUNDIDO} />
      </Sequence>
      <Sequence
        name="Recorrido"
        from={inicioFrames(bRecorrido, fps)}
        durationInFrames={duracionFrames(bRecorrido, fps) + FUNDIDO}
        premountFor={fps}
      >
        <Recorrido fundido={FUNDIDO} recorrido={recorrido} />
      </Sequence>
      <Sequence
        name="Impacto"
        from={inicioFrames(impacto, fps)}
        durationInFrames={duracionFrames(impacto, fps) + FUNDIDO}
        premountFor={fps}
      >
        <Impacto fundido={FUNDIDO} />
      </Sequence>
      <Sequence
        name="Cierre"
        from={inicioFrames(cierre, fps)}
        durationInFrames={duracionFrames(cierre, fps)}
        premountFor={fps}
      >
        <Cierre fundido={FUNDIDO} />
      </Sequence>

      {mostrarSubtitulos ? (
        <Sequence name="Subtítulos" layout="absolute-fill">
          <Subtitulos lineas={contenido.subtitulos_voz} />
        </Sequence>
      ) : null}

      {hayVoz ? <Audio name="Voz" src={staticFile("voz.mp3")} /> : null}
      {hayMusica ? (
        <Audio
          name="Música"
          src={staticFile("musica.mp3")}
          loop
          volume={(f) =>
            interpolate(
              f,
              [0, fps, durationInFrames - 2 * fps, durationInFrames],
              [0, volumenMusica * (hayVoz ? 0.6 : 1), volumenMusica * (hayVoz ? 0.6 : 1), 0],
              { extrapolateLeft: "clamp", extrapolateRight: "clamp" },
            )
          }
        />
      ) : null}
    </AbsoluteFill>
  );
};
