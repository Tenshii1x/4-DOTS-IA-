// Todos los valores son segundos absolutos desde el inicio del MP4.
// Al cambiar la voz, conserva los arranques de párrafo y reajusta las marcas internas
// de los primeros 42 s según la nueva locución. Los movimientos 3D usan su tiempo propio.
export const PARRAFOS_VOZ = [0.6, 22.2, 42.4, 57.6, 74.6, 97.4, 109.6] as const;

export const PROBLEMA = {
  unaSalida: 2.2,         // «una sola salida»
  llegaCamion: 3.66,      // Entrada antes de «el camión llegó»
  sofaNoPasa: 4.96,      // «era demasiado chico»
  cajas: 6.48,           // Preparación de la caja
  caeCaja: 8.15,         // Plano de caída
  viajeUno: 8.96,        // Resumen visual de «se fue con la mitad»
  viajeDos: 9.5,         // Primer regreso
  huecosPlano: 10.4,     // Abrimos el interior antes de «huecos»
  huecos: 10.76,         // «huecos»: contornos y rótulo
  tresViajes: 12.2,      // Tercer viaje tras «otras no cabían»
  acomodo: 13.31,        // «Pasaron horas acomodando»
  reloj: 15.17,          // «el reloj avanzaba»
  subeCosto: 16.62,      // «el costo subía»
  costoIncierto: 18.08,  // «cuánto terminaría pagando»
  levantaCelular: 20.15, // Lucía reacciona y levanta el celular
} as const;

export const SOLUCION = {
  fotografia: 23.72,    // «fotografía»: toque del obturador
  reconoce: 26.14,      // «reconoce objetos»
  pregunta: 28.4,      // «pregunta lo que falta»
  respuesta: 29.1,     // Aparece la respuesta de Lucía antes de «calcula»
  calcula: 30.1,       // «calcula volumen y peso»
  recomienda: 31.6,    // «recomienda camión y ayudantes»
  precio: 33.26,       // «estima un rango de precio»
  revisa: 35.5,        // «revisa la cotización»: botón Generar PDF visible
  pdf: 36.9,           // «genera el PDF»: toque en Generar PDF
  pdfListo: 37.2,      // Confirmación del PDF y botón Pedir camión
  pedido: 37.93,       // «pide el camión»: toque en Pedir camión
  pedidoListo: 38.23,  // Confirmación del pedido
  armado: 38.9,        // «todo listo»: entra el plan de carga
  cargaLista: 39.8,    // Las ocho piezas ya están asentadas
  unViaje: 40,         // «un solo viaje»: rótulo final
} as const;
