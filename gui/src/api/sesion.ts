import type { EstadoSesion } from './tipos';

// Cuenta regresiva de una sesión alojada. Se cuenta con el reloj del navegador corregido por la
// diferencia con el del servidor: el del navegador puede estar corrido y el que manda es el de la VM.

export interface Sesion { vence: number; desfase: number }

export function desdeEstado(e: EstadoSesion, ahoraLocalMs: number): Sesion | null {
  if (typeof e.vence !== 'number' || typeof e.ahora !== 'number') return null;
  return { vence: e.vence, desfase: e.ahora - ahoraLocalMs / 1000 };
}

// Segundos que quedan (0 si ya terminó).
export function restante(s: Sesion, ahoraLocalMs: number): number {
  return Math.max(0, s.vence - (ahoraLocalMs / 1000 + s.desfase));
}

// Minutos para mostrar: hacia arriba, así "1 min" dura hasta el final y 0 es solo "terminó".
export function minutos(segundos: number): number {
  return Math.ceil(segundos / 60);
}
