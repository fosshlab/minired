# Herramientas estilo Packet Tracer

Las herramientas están en la paleta, arriba de los equipos. **Esc** vuelve a Seleccionar.

## PDU simple y escenario

Clic en el equipo de origen y después en el de destino: el PDU queda en la lista **Escenario**, abajo
a la derecha. Con la red iniciada se envía un ping real; la IP del destino se resuelve en ese momento
(también si la entregó un DHCP o se cambió en vivo). Cada fila se puede volver a disparar y muestra
Éxito o Fallido y la hora. El escenario se guarda con el laboratorio, así que sirve para dejar
armada una consigna.

![Escenario de PDU y luces de enlace](img/luces_escenario.png){ loading=lazy }

## PDU complejo

Igual que el simple, pero al elegir el destino se abre un diálogo para elegir:

- **ICMP** con TTL, tamaño y cantidad;
- **TCP** a un puerto: SYN-ACK si hay un servicio escuchando, RST si no, nada si un filtro lo descarta;
- **UDP** a un puerto: la respuesta del servicio, o un ICMP "puerto inalcanzable".

Con un **TTL chico**, el resultado dice qué router descartó el paquete. El escenario muestra el tipo
(`TCP 80`, `ICMP · TTL 1`) y la explicación de lo que respondió la red. Es una buena forma de mostrar
que una ACL que deniega ICMP no impide una conexión HTTP.

![Diálogo del PDU complejo](img/pdu_complejo.png){ loading=lazy }

## Luces de enlace

Con la red en marcha, cada extremo de cable muestra el **estado real** de su interfaz: verde arriba,
roja abajo y ámbar mientras la red arranca. También refleja lo que se haga en la terminal, por
ejemplo `ip link set dev pc1-eth0 down`. Desde el panel de un enlace se puede **bajar y subir** el
cable, y en el diseño un cable se puede marcar como **desconectado**.

## Encender y apagar equipos

El botón ⏻ del panel enciende o apaga cualquier equipo, también un switch. Apagado, todas sus
interfaces quedan abajo: se ponen rojas las luces de los dos extremos de sus cables, el equipo se ve
gris, no envía ni recibe nada y no abre terminal ni Escritorio. Al encenderlo arranca sin tabla ARP o
MAC, como recién prendido, y respeta los cables que se bajaron a mano.

![Servidor apagado](img/equipo_apagado.png){ loading=lazy }

## Escritorio de la PC

PC y servidores tienen un **Escritorio** como el de Packet Tracer:

- **Configuración IP**: estática o DHCP, aplicada en vivo. Por defecto también se guarda en el diseño.
- **Símbolo del sistema**: la terminal `bash` del equipo.
- **Navegador web**: pide la página por HTTP desde la PC (con su DNS y sus rutas) y la muestra sin
  scripts.

<div class="grid" markdown>

![Configuración IP](img/escritorio_ip.png){ loading=lazy }

![Navegador web](img/navegador.png){ loading=lazy }

</div>

## Lupa

Con la red iniciada, clic en un equipo: **tabla MAC** de un switch (con VLAN y modo del puerto), o
**tablas ARP y de rutas** de PC, servidores y routers (con el origen de cada ruta: conectada, OSPF,
estática, DHCP), leídas en ese momento.

![Lupa sobre la tabla MAC de un switch](img/lupa_mac.png){ loading=lazy }

## Notas

Clic en el lienzo crea una nota de texto, útil para escribir la consigna. Se edita en el panel
derecho y se guarda con el laboratorio.
