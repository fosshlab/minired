# Colaborar

minired es software libre (BSD-3-Clause) y está abierto a la comunidad académica. Nos interesa
especialmente sumar **docentes, estudiantes e investigadores** de universidades e institutos.

## Formas de participar

- **Usarlo en clase** y contarnos cómo fue: qué funcionó, qué confundió a los estudiantes, qué falta.
- **Proponer prácticas**: un laboratorio en JSON (se exporta desde el botón Guardar) con su consigna
  y su escenario de PDU.
- **Reportar errores** o pedir funciones en los
  [issues del repositorio](https://github.com/fosshlab/minired/issues).
- **Contribuir código**: interfaz (React/TypeScript), servidor (Python/FastAPI), interpretación de
  protocolos o nuevas prácticas. Cada cambio llega con sus pruebas.
- **Traducir**: la interfaz está en castellano, inglés y portugués. Los textos están en
  `gui/src/i18n/` (interfaz) y `minired/idiomas/` (servidor), y las pruebas avisan si falta alguno.
  Se pueden sumar idiomas y mejorar las traducciones.
- **Investigar con nosotros**: evaluación del impacto en el aprendizaje, comparación con
  simuladores, uso en educación a distancia.

## Cómo enviar un cambio

1. Abrí un issue contando qué querés hacer (así evitamos trabajo duplicado).
2. Hacé un fork y una rama; seguí el estilo del código (nombres en castellano, comentarios breves
   que expliquen el porqué).
3. Corré las pruebas sin root y, si tocás la red, las pruebas root en una VM
   (ver [Instalación](instalacion.md#pruebas)).
4. Abrí el pull request.

## Contacto

[FOSSHLab](https://fosshlab.org) · [fosshlab.org/contacto](https://fosshlab.org/contacto/)
