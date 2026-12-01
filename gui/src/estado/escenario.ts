import type { EstadoRed, Nodo, Nota, PduSimple } from '../api/tipos';

// Lógica pura de las herramientas estilo Packet Tracer: PDU simple, notas y luces de enlace.

export type Herramienta = 'seleccionar' | 'pdu' | 'lupa' | 'nota';

function siguiente(prefijo: string, usados: string[]) {
  const s = new Set(usados);
  for (let i = 1; ; i++) if (!s.has(`${prefijo}${i}`)) return `${prefijo}${i}`;
}

// Un PDU va entre equipos con IP: un switch no puede ser origen ni destino.
export function motivoNoExtremo(nodo: Nodo | undefined): string | null {
  if (!nodo) return 'equipo inexistente';
  if (nodo.tipo === 'switch') return `${nodo.nombre} es un switch: no tiene IP para hacer ping. Elegí una PC, un servidor o un router.`;
  return null;
}

export function nuevoPdu(pdus: PduSimple[], origen: string, destino: string): PduSimple {
  return { id: siguiente('u', pdus.map((p) => p.id)), origen, destino };
}

export function nuevaNota(notas: Nota[], idsNodos: string[], x: number, y: number): Nota {
  return { id: siguiente('nota', [...notas.map((n) => n.id), ...idsNodos]), x, y, texto: '' };
}

// Al borrar equipos, los PDU que los usan dejan de tener sentido.
export function pdusSin(pdus: PduSimple[], nodosBorrados: Set<string>) {
  return pdus.filter((p) => !nodosBorrados.has(p.origen) && !nodosBorrados.has(p.destino));
}

export function horaLocal(d = new Date()) {
  return d.toTimeString().slice(0, 8);
}

export type ColorLuz = 'verde' | 'roja' | 'ambar' | null;

// Luz de un extremo de enlace, como los triángulos de Packet Tracer:
//  - red iniciando o deteniéndose: ámbar;
//  - red activa: roja si el servidor informó el enlace bajado; si no, el estado REAL de la
//    interfaz (también lo que se haga con "ip link set down" en la terminal);
//  - diseño: roja solo si el cable está marcado como desconectado.
export function colorLuz(estado: EstadoRed, arriba: boolean | undefined, caido: boolean, desconectado: boolean): ColorLuz {
  if (estado === 'iniciando' || estado === 'deteniendo') return 'ambar';
  if (estado === 'activa') {
    if (caido) return 'roja';                 // bajado desde minired: no esperar a la próxima lectura
    return arriba === false ? 'roja' : 'verde';
  }
  return desconectado ? 'roja' : null;
}
