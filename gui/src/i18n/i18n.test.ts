import { describe, expect, test } from 'vitest';
import { EN } from './en';
import { PT } from './pt';
import { normalizar, traducir } from './index';

// Código fuente de la GUI (sin pruebas ni catálogos), leído por Vite como texto.
const FUENTES = import.meta.glob(['../**/*.ts', '../**/*.tsx', '!../**/*.test.ts', '!./**'],
  { query: '?raw', import: 'default', eager: true }) as Record<string, string>;

function marcados(): Map<string, string> {
  const vistos = new Map<string, string>();
  for (const [archivo, src] of Object.entries(FUENTES)) {
    for (const m of src.matchAll(/\btr\(\s*("(?:[^"\\]|\\.)*")/g)) {
      const texto = JSON.parse(m[1]) as string;
      if (!vistos.has(texto)) vistos.set(texto, archivo);
    }
  }
  return vistos;
}

const MARCAS = (s: string) => (s.match(/\{\d+\}/g) ?? []).sort();

describe.each([['en', EN], ['pt', PT]] as const)('catálogo %s', (_nombre, catalogo) => {
  test('tiene todos los textos marcados y ninguno de más', () => {
    const textos = marcados();
    expect(textos.size).toBeGreaterThan(300);
    const faltan = [...textos.keys()].filter((k) => !(k in catalogo));
    expect(faltan).toEqual([]);
    const sobran = Object.keys(catalogo).filter((k) => !textos.has(k));
    expect(sobran).toEqual([]);
  });
  test('conserva los marcadores {0}, {1}…', () => {
    for (const [es, trad] of Object.entries(catalogo)) {
      expect(MARCAS(trad), es).toEqual(MARCAS(es));
      expect(trad.trim().length, es).toBeGreaterThan(0);
    }
  });
});

test('traducir, respaldo y valores', () => {
  expect(normalizar('pt-BR')).toBe('pt');
  expect(normalizar('fr')).toBeNull();
  expect(traducir('en', 'Guardar')).toBe('Save');
  expect(traducir('pt', 'texto que no está')).toBe('texto que no está');
  expect(traducir('en', 'Eco ICMP {0} → {1}', 'q1', 'q2')).toBe('ICMP echo q1 → q2');
  expect(traducir('es', 'Eco ICMP {0} → {1}', 'q1', 'q2')).toBe('Eco ICMP q1 → q2');
});
