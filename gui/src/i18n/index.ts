// Idiomas de la interfaz: castellano (original), inglés y portugués.
//
// Los textos se escriben en castellano y se traducen con t('texto en castellano', ...valores):
// los catálogos (en.ts, pt.ts) usan ese mismo texto como clave y {0}, {1}… marcan los valores.
// Un texto sin traducir sale en castellano. El idioma se elige al cargar la página (preferencia
// guardada o el del navegador); cambiarlo guarda la preferencia y recarga la página.

import { EN } from './en';
import { PT } from './pt';

export type Idioma = 'es' | 'en' | 'pt';
export const IDIOMAS: { codigo: Idioma; nombre: string }[] = [
  { codigo: 'es', nombre: 'Español' },
  { codigo: 'en', nombre: 'English' },
  { codigo: 'pt', nombre: 'Português' },
];
const CLAVE = 'minired.idioma';
const CATALOGOS: Record<Idioma, Record<string, string>> = { es: {}, en: EN, pt: PT };

export function normalizar(codigo: string | null | undefined): Idioma | null {
  const c = (codigo ?? '').trim().toLowerCase().slice(0, 2);
  return c === 'es' || c === 'en' || c === 'pt' ? c : null;
}

function elegir(): Idioma {
  try {
    const guardado = normalizar(localStorage.getItem(CLAVE));
    if (guardado) return guardado;
  } catch { /* sin almacenamiento */ }
  const nav = typeof window !== 'undefined' && typeof navigator !== 'undefined' ? navigator.languages ?? [navigator.language] : [];
  for (const l of nav) { const c = normalizar(l); if (c) return c; }
  return 'es';
}

export const idioma: Idioma = elegir();
if (typeof document !== 'undefined') document.documentElement.lang = idioma;

export function traducir(codigo: Idioma, texto: string, ...valores: unknown[]): string {
  const base = CATALOGOS[codigo][texto] ?? texto;
  return valores.length ? base.replace(/\{(\d+)\}/g, (m, i) => (Number(i) < valores.length ? String(valores[Number(i)]) : m)) : base;
}

export function tr(texto: string, ...valores: unknown[]): string {
  return traducir(idioma, texto, ...valores);
}

export function cambiarIdioma(codigo: Idioma, antes?: () => void) {
  if (codigo === idioma) return;
  try { localStorage.setItem(CLAVE, codigo); } catch { /* sin almacenamiento: dura esta sesión */ }
  antes?.();
  window.location.reload();
}
