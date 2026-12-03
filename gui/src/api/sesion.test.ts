import { expect, test } from 'vitest';
import { desdeEstado, minutos, restante } from './sesion';

test('sin vencimiento no hay cuenta regresiva', () => {
  expect(desdeEstado({ vence: null, ahora: 1000 }, 0)).toBeNull();
});

test('cuenta con el reloj del servidor aunque el del navegador esté corrido', () => {
  // el navegador va 300 s atrasado respecto de la VM
  const s = desdeEstado({ vence: 2000, ahora: 1400 }, 1100 * 1000)!;
  expect(restante(s, 1100 * 1000)).toBe(600);
  expect(restante(s, 1400 * 1000)).toBe(300);
  expect(restante(s, 1800 * 1000)).toBe(0);
});

test('minutos hacia arriba', () => {
  expect(minutos(600)).toBe(10);
  expect(minutos(61)).toBe(2);
  expect(minutos(1)).toBe(1);
  expect(minutos(0)).toBe(0);
});
