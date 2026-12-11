import React from "react";
import { Composition, Folder } from "remotion";
import { bloque, duracionFrames, duracionTotalFrames, FPS } from "./contenido";
import { CotizaCarga, esquemaVideo } from "./CotizaCarga";
import { Cierre } from "./escenas/Cierre";
import { Impacto } from "./escenas/Impacto";
import { Problema } from "./escenas/Problema";
import { Recorrido } from "./escenas/Recorrido";
import { Solucion } from "./escenas/Solucion";
import { VistaModelos } from "./escenas/VistaModelos";
import { leerRecorrido } from "./helpers/metadata-recorrido";

// Composición principal: CotizaCarga (1920×1080, 30 fps, máx. 2:00).
// La carpeta "Bloques" sirve para revisar cada parte por separado.
export const RemotionRoot: React.FC = () => {
  return (
    <>
      <Composition
        id="CotizaCarga"
        component={CotizaCarga}
        fps={FPS}
        width={1920}
        height={1080}
        durationInFrames={duracionTotalFrames()}
        schema={esquemaVideo}
        defaultProps={{
          mostrarSubtitulos: false,
          volumenMusica: 0.12,
          recorrido: null,
        }}
        calculateMetadata={async ({ props }) => ({
          durationInFrames: duracionTotalFrames(),
          props: { ...props, recorrido: await leerRecorrido() },
        })}
      />
      <Composition id="VistaModelos" component={VistaModelos} fps={30} width={1920} height={1080} durationInFrames={1} />
      <Folder name="Bloques">
        <Composition
          id="Problema"
          component={Problema}
          fps={FPS}
          width={1920}
          height={1080}
          durationInFrames={duracionFrames(bloque("problema"), FPS)}
        />
        <Composition
          id="Solucion"
          component={Solucion}
          fps={FPS}
          width={1920}
          height={1080}
          durationInFrames={duracionFrames(bloque("solucion"), FPS)}
        />
        <Composition
          id="Recorrido"
          component={Recorrido}
          fps={FPS}
          width={1920}
          height={1080}
          durationInFrames={duracionFrames(bloque("recorrido"), FPS)}
          defaultProps={{ recorrido: null }}
          calculateMetadata={async ({ props }) => ({
            props: { ...props, recorrido: await leerRecorrido() },
          })}
        />
        <Composition
          id="Impacto"
          component={Impacto}
          fps={FPS}
          width={1920}
          height={1080}
          durationInFrames={duracionFrames(bloque("impacto"), FPS)}
        />
        <Composition
          id="Cierre"
          component={Cierre}
          fps={FPS}
          width={1920}
          height={1080}
          durationInFrames={duracionFrames(bloque("cierre"), FPS)}
        />
      </Folder>
    </>
  );
};
