import { api, ErrorApi } from '../api/cliente';
import type { PduSimple } from '../api/tipos';
import { horaLocal } from '../estado/escenario';
import { useLab } from '../estado/labStore';
import { usePanel } from '../estado/panelStore';

// Dispara un PDU: tráfico real de origen a destino (la IP del destino la resuelve el servidor,
// también si la entregó un DHCP). Simple = un ping; complejo = ICMP con TTL/tamaño, o TCP/UDP a
// un puerto. Con la simulación activa, sus paquetes se ven paso a paso.
export async function dispararPdu(pdu: PduSimple) {
  const { setResultado } = usePanel.getState();
  setResultado(pdu.id, { estado: 'en_curso', hora: horaLocal(), salida: '' });
  try {
    const { id: _id, ...pedido } = pdu;
    const r = await api.post<{ exito: boolean; ip: string | null; salida: string; detalle?: string }>('/api/pdus/disparar', pedido);
    setResultado(pdu.id, { estado: r.exito ? 'exito' : 'fallido', ip: r.ip ?? undefined, hora: horaLocal(),
      salida: r.salida, detalle: r.detalle });
  } catch (e) {
    const texto = e instanceof ErrorApi ? e.message : String(e);
    setResultado(pdu.id, { estado: 'error', hora: horaLocal(), salida: texto });
    useLab.getState().avisar(texto);
  }
}

export async function dispararTodos() {
  for (const pdu of useLab.getState().pdus) await dispararPdu(pdu);
}
