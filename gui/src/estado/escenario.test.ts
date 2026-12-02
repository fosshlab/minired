import { describe, expect, it } from 'vitest';
import type { Nodo } from '../api/tipos';
import { colorLuz, errorOpcionesPdu, motivoNoExtremo, nuevaNota, nuevoPdu, pdusSin, tipoPdu } from './escenario';

const nodo = (id: string, tipo: Nodo['tipo']): Nodo => ({ id, tipo, nombre: id, x: 0, y: 0, interfaces: [] });

describe('PDU simple', () => {
  it('no acepta switches y numera sin repetir', () => {
    expect(motivoNoExtremo(nodo('s1', 'switch'))).toContain('es un switch');
    expect(motivoNoExtremo(nodo('pc1', 'pc'))).toBeNull();
    expect(motivoNoExtremo(nodo('r1', 'router'))).toBeNull();
    expect(motivoNoExtremo(undefined)).toBe('equipo inexistente');
    const a = nuevoPdu([], 'pc1', 'pc2');
    expect(a).toEqual({ id: 'u1', origen: 'pc1', destino: 'pc2' });
    expect(nuevoPdu([a, { id: 'u3', origen: 'x', destino: 'y' }], 'pc2', 'pc1').id).toBe('u2');
  });

  it('borrar un equipo se lleva sus PDU', () => {
    const pdus = [{ id: 'u1', origen: 'a', destino: 'b' }, { id: 'u2', origen: 'b', destino: 'c' }, { id: 'u3', origen: 'c', destino: 'd' }];
    expect(pdusSin(pdus, new Set(['b'])).map((p) => p.id)).toEqual(['u3']);
  });
});

describe('notas', () => {
  it('el id no choca con equipos ni con otras notas', () => {
    expect(nuevaNota([], ['nota1'], 10, 20)).toEqual({ id: 'nota2', x: 10, y: 20, texto: '' });
  });
});

describe('luces de enlace', () => {
  it('como en Packet Tracer: ámbar al arrancar, verde/roja según la interfaz real', () => {
    expect(colorLuz('iniciando', undefined, false, false)).toBe('ambar');
    expect(colorLuz('activa', true, false, false)).toBe('verde');
    expect(colorLuz('activa', false, false, false)).toBe('roja');       // bajado a mano en la terminal
    expect(colorLuz('activa', undefined, true, false)).toBe('roja');    // todavía sin consultar
    expect(colorLuz('activa', undefined, false, false)).toBe('verde');
    expect(colorLuz('activa', true, true, false)).toBe('roja');        // lectura vieja: manda el servidor
    expect(colorLuz('diseño', undefined, false, true)).toBe('roja');    // cable desconectado
    expect(colorLuz('diseño', undefined, false, false)).toBeNull();
  });
});

describe('PDU complejo', () => {
  it('guarda solo los campos de su protocolo', () => {
    expect(nuevoPdu([], 'a', 'b', { protocolo: 'tcp', puerto: 80, tamano: 100, cantidad: 3 }))
      .toEqual({ id: 'u1', origen: 'a', destino: 'b', protocolo: 'tcp', puerto: 80 });
    expect(nuevoPdu([], 'a', 'b', { protocolo: 'icmp', ttl: 1, tamano: 0, cantidad: 1 }))
      .toEqual({ id: 'u1', origen: 'a', destino: 'b', ttl: 1, tamano: 0 });
    expect(nuevoPdu([], 'a', 'b')).toEqual({ id: 'u1', origen: 'a', destino: 'b' });
  });
  it('describe el tipo como la lista de PT', () => {
    expect(tipoPdu({})).toBe('ICMP');
    expect(tipoPdu({ protocolo: 'udp', puerto: 53, ttl: 2 })).toBe('UDP 53 · TTL 2');
    expect(tipoPdu({ ttl: 1, tamano: 1000, cantidad: 3 })).toBe('ICMP · TTL 1 · 1000 B · ×3');
  });
  it('valida con los límites del servidor', () => {
    expect(errorOpcionesPdu({ protocolo: 'tcp', puerto: 80 })).toBeNull();
    expect(errorOpcionesPdu({ protocolo: 'tcp', puerto: null })).toMatch(/puerto/);
    expect(errorOpcionesPdu({ protocolo: 'udp', puerto: 70000 })).toMatch(/puerto/);
    expect(errorOpcionesPdu({ ttl: 0 })).toMatch(/TTL/);
    expect(errorOpcionesPdu({ ttl: Number('x') })).toMatch(/TTL/);
    expect(errorOpcionesPdu({ tamano: 1401 })).toMatch(/tamaño/);
    expect(errorOpcionesPdu({ cantidad: 6 })).toMatch(/cantidad/);
  });
});
