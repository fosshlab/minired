import { useEffect, useState } from 'react';
import { api, ErrorApi } from '../api/cliente';
import { useLab } from '../estado/labStore';
import { usePanel } from '../estado/panelStore';
import { tr } from '../i18n';

interface Tablas {
  arp?: { ip: string; mac: string | null; intf: string; estado: string }[];
  rutas?: { destino: string; via: string | null; intf: string; origen: string }[];
  mac?: { intf: string; vlan: number; mac: string; modo: string }[];
}

const TITULO = { mac: tr("Tabla MAC"), arp: tr("Tabla ARP"), rutas: tr("Tabla de rutas") } as const;

// Lupa (Inspect de Packet Tracer): las tablas del equipo, leídas en este momento.
export function Lupa() {
  const { lupa, setLupa } = usePanel();
  const nodo = useLab((s) => s.nodos.find((n) => n.id === lupa));
  const [tablas, setTablas] = useState<Tablas | null>(null);
  const [tabla, setTabla] = useState<keyof Tablas>('arp');
  const [error, setError] = useState<string | null>(null);

  const leer = () => {
    if (!lupa) return;
    setError(null);
    api.get<Tablas>(`/api/nodos/${lupa}/tablas`)
      .then((t) => { setTablas(t); setTabla((actual) => (actual in t ? actual : (Object.keys(t)[0] as keyof Tablas))); })
      .catch((e) => setError(e instanceof ErrorApi ? e.message : String(e)));
  };
  useEffect(() => { setTablas(null); leer(); }, [lupa]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!lupa || !nodo) return null;
  const claves = tablas ? (Object.keys(tablas) as (keyof Tablas)[]) : [];
  return (
    <div className="ventana-lupa" role="dialog" aria-label={`Inspeccionar ${nodo.nombre}`}>
      <div className="ventana-cabecera">
        <b>🔍 {nodo.nombre}</b>
        <span className="pestanas-mini">
          {claves.map((k) => <button key={k} className={k === tabla ? 'activa' : ''} onClick={() => setTabla(k)}>{TITULO[k]}</button>)}
        </span>
        <button className="chico" onClick={leer}>{tr("Actualizar")}</button>
        <button className="cerrar" onClick={() => setLupa(null)} aria-label={tr("Cerrar lupa")}>✕</button>
      </div>
      {error && <p className="aviso">{error}</p>}
      {!tablas && !error && <p className="tenue">{tr("Leyendo…")}</p>}
      {tablas && tabla === 'arp' && tablas.arp && (
        <table><thead><tr><th>{tr("IP")}</th><th>{tr("MAC")}</th><th>{tr("Interfaz")}</th><th>{tr("Estado")}</th></tr></thead>
          <tbody>{tablas.arp.length ? tablas.arp.map((f) => (
            <tr key={f.ip + f.intf}><td>{f.ip}</td><td>{f.mac ?? '—'}</td><td>{f.intf}</td><td>{f.estado.toLowerCase()}</td></tr>
          )) : <tr><td colSpan={4} className="tenue">{tr("Vacía: todavía no habló con nadie.")}</td></tr>}</tbody></table>
      )}
      {tablas && tabla === 'rutas' && tablas.rutas && (
        <table><thead><tr><th>{tr("Destino")}</th><th>{tr("Siguiente salto")}</th><th>{tr("Interfaz")}</th><th>{tr("Origen")}</th></tr></thead>
          <tbody>{tablas.rutas.map((f) => (
            <tr key={f.destino + f.intf}><td>{f.destino}</td><td>{f.via ?? tr("conectada")}</td><td>{f.intf}</td><td>{f.origen}</td></tr>
          ))}</tbody></table>
      )}
      {tablas && tabla === 'mac' && tablas.mac && (
        <table><thead><tr><th>{tr("VLAN")}</th><th>{tr("MAC")}</th><th>{tr("Puerto")}</th><th>{tr("Modo")}</th></tr></thead>
          <tbody>{tablas.mac.length ? tablas.mac.map((f) => (
            <tr key={f.mac + f.vlan}><td>{f.vlan || '—'}</td><td>{f.mac}</td><td>{f.intf}</td><td>{f.modo}</td></tr>
          )) : <tr><td colSpan={4} className="tenue">{tr("Vacía: el switch todavía no aprendió ninguna MAC.")}</td></tr>}</tbody></table>
      )}
    </div>
  );
}
