import { api, ErrorApi } from '../api/cliente';
import type { PduSimple } from '../api/tipos';
import { horaLocal } from '../estado/escenario';
import { useLab } from '../estado/labStore';
import { usePanel } from '../estado/panelStore';

// Dispara un PDU simple: un ping real de origen a destino (la IP del destino la resuelve el
// servidor, también si la entregó un DHCP). Con la simulación activa, sus paquetes se ven paso a paso.
export async function dispararPdu(pdu: PduSimple) {
  const { setResultado } = usePanel.getState();
  setResultado(pdu.id, { estado: 'en_curso', hora: horaLocal(), salida: '' });
  try {
    const r = await api.post<{ exito: boolean; ip: string; salida: string }>('/api/pdus/disparar',
      { origen: pdu.origen, destino: pdu.destino });
    setResultado(pdu.id, { estado: r.exito ? 'exito' : 'fallido', ip: r.ip, hora: horaLocal(), salida: r.salida });
  } catch (e) {
    const texto = e instanceof ErrorApi ? e.message : String(e);
    setResultado(pdu.id, { estado: 'error', hora: horaLocal(), salida: texto });
    useLab.getState().avisar(texto);
  }
}

export async function dispararTodos() {
  for (const pdu of useLab.getState().pdus) await dispararPdu(pdu);
}
