import type { EstadoRed, Nodo, Nota, OpcionesPdu, PduSimple } from '../api/tipos';
import { tr } from '../i18n';

// Lógica pura de las herramientas estilo Packet Tracer: PDU simple, notas y luces de enlace.

export type Herramienta = 'seleccionar' | 'pdu' | 'pdu-complejo' | 'lupa' | 'nota';

function siguiente(prefijo: string, usados: string[]) {
  const s = new Set(usados);
  for (let i = 1; ; i++) if (!s.has(`${prefijo}${i}`)) return `${prefijo}${i}`;
}

// Un PDU va entre equipos con IP: un switch no puede ser origen ni destino.
export function motivoNoExtremo(nodo: Nodo | undefined): string | null {
  if (!nodo) return tr("equipo inexistente");
  if (nodo.tipo === 'switch') return tr("{0} es un switch: no tiene IP para hacer ping. Elegí una PC, un servidor o un router.", nodo.nombre);
  return null;
}

export function nuevoPdu(pdus: PduSimple[], origen: string, destino: string, opciones: OpcionesPdu = {}): PduSimple {
  const pdu: PduSimple = { id: siguiente('u', pdus.map((p) => p.id)), origen, destino };
  // Solo los campos que el servidor acepta para ese protocolo (y sin vacíos).
  const protocolo = opciones.protocolo ?? 'icmp';
  if (protocolo !== 'icmp') {
    pdu.protocolo = protocolo;
    pdu.puerto = opciones.puerto ?? null;
  }
  if (opciones.ttl) pdu.ttl = opciones.ttl;
  if (protocolo === 'icmp') {
    if (opciones.tamano != null) pdu.tamano = opciones.tamano;
    if (opciones.cantidad && opciones.cantidad > 1) pdu.cantidad = opciones.cantidad;
  }
  return pdu;
}

// Columna "Tipo" del escenario: ICMP, TCP 80, UDP 53, con TTL si se eligió.
export function tipoPdu(p: OpcionesPdu): string {
  const base = p.protocolo && p.protocolo !== 'icmp' ? `${p.protocolo.toUpperCase()} ${p.puerto}` : 'ICMP';
  const extras = [p.ttl ? `TTL ${p.ttl}` : '', p.tamano != null ? `${p.tamano} B` : '',
    p.cantidad && p.cantidad > 1 ? `×${p.cantidad}` : ''].filter(Boolean);
  return extras.length ? `${base} · ${extras.join(' · ')}` : base;
}

// Error de validación del diálogo del PDU complejo (los mismos límites que el servidor).
export function errorOpcionesPdu(o: OpcionesPdu): string | null {
  const entero = (v: number | null | undefined, min: number, max: number) =>
    v == null || (Number.isInteger(v) && v >= min && v <= max);
  if (o.protocolo && o.protocolo !== 'icmp' && (o.puerto == null || !entero(o.puerto, 1, 65535)))
    return tr("El puerto de destino va de 1 a 65535.");
  if (!entero(o.ttl, 1, 255)) return tr("El TTL va de 1 a 255.");
  if (!entero(o.tamano, 0, 1400)) return tr("El tamaño va de 0 a 1400 bytes.");
  if (!entero(o.cantidad, 1, 5)) return tr("La cantidad va de 1 a 5.");
  return null;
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
