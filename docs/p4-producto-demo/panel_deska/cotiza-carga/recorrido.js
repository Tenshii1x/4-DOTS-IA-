// Recorrido funcional del sistema real (app desplegada en https://cotiza-carga.onrender.com, IA real, 12/12/2026).
// Capturas de la cotización CASO-000007; respuestas reales de la API ("simulado": false).
window.RECORRIDO = {
  caso: 'CASO-000007',
  app: 'https://cotiza-carga.onrender.com',
  resultado: { objetos: 'sofá, lámpara de pie, 4 cajas, maleta y planta pequeña', volumen_m3: 2.5, peso_kg: 193, vehiculo: 'Camioneta de caja 10 pies (1.3 t)', ayudantes: 2, precio: 'US$ 70–100' },
  pasos: [
    { img: 'recorrido/01-inicio.jpg', titulo: 'Datos del traslado', texto: 'La persona indica de dónde sale, a dónde va, el piso y el acceso.' },
    { img: 'recorrido/02-evidencia.jpg', titulo: 'Foto de la sala', texto: 'Sube una foto por área. No necesita saber medidas ni metros cúbicos.' },
    { img: 'recorrido/03-analizando.jpg', titulo: 'La IA analiza', texto: 'Un modelo de visión real (OpenRouter) mira la foto.' },
    { img: 'recorrido/04-deteccion.jpg', titulo: 'Reconoce los objetos', texto: 'Detectó sofá, lámpara de pie, 4 cajas, maleta y planta pequeña, y los cruzó con el catálogo.' },
    { img: 'recorrido/05-pregunta.jpg', titulo: 'Pregunta lo que no sabe', texto: '¿Qué hay en las 4 cajas cerradas? También aclara qué tipo de sofá y de lámpara es.' },
    { img: 'recorrido/06-respuesta.jpg', titulo: 'La persona responde', texto: '«Dos de ropa y dos de libros». El agente separa las cajas y les asigna peso.' },
    { img: 'recorrido/07-lista.jpg', titulo: 'Confirma el inventario', texto: 'Revisa la lista, corrige si hace falta y confirma.' },
    { img: 'recorrido/08-cotizacion.jpg', titulo: 'Cotización', texto: '2,5 m³ y 193 kg → camioneta de 10 pies, 2 ayudantes, US$ 70–100.' },
    { img: 'recorrido/09-documento.jpg', titulo: 'PDF y código de caso', texto: 'Descarga el PDF y guarda el código CASO-000007 para seguir su caso.' },
  ],
};
