# Simulación de tráfico real

Con la red iniciada, el botón **Simulación** arranca una captura en cada extremo de cada cable. Todo
lo que se ve después (sobres que viajan, eventos, capas, decisiones) sale de esas capturas.

!!! info "La regla del proyecto: nunca se inventa un paquete"
    minired no emula protocolos: interpreta lo que de verdad pasó por la red Linux. Si algo no se
    pudo observar, lo dice ("no se observó la salida") en lugar de dibujarlo.

## Dos modos

=== "Simple (estilo Packet Tracer)"

    - Cada **sobre viaja por el cable y se detiene en el equipo** que lo recibe. Cuando un switch
      inunda, salen varios sobres a la vez.
    - Etiquetas en el idioma de la interfaz (castellano, inglés o portugués) y con nombres de equipos: "ARP: ¿quién tiene 10.0.0.2?",
      "Eco ICMP pc1 → pc2", "DHCP Discover: dc1 busca un servidor", "HTTP GET /".
    - Clic en un sobre o en un evento: **vista OSI** del equipo, con las capas de entrada y de salida
      y las **decisiones numeradas** ("la MAC de destino es broadcast: el switch inunda",
      "la tabla de rutas tiene una ruta…, TTL 64 → 63", "el NAT cambió la IP de origen").
    - El tráfico de fondo (hellos de OSPF, re-verificaciones ARP de Linux) se oculta, con una casilla
      para verlo.

=== "Avanzado (estilo Wireshark)"

    - Lista de paquetes numerada por tiempo, con filtro.
    - Árbol de capas decodificado por `tshark` y bytes en hexadecimal.
    - Descarga de un **PCAPng** con una interfaz por extremo de cable, para abrir en Wireshark.

![Vista OSI de un NAT](img/osi_nat.png){ loading=lazy }

## De dónde sale cada decisión

Cada decisión de la vista OSI indica su **fuente**, para que el estudiante sepa qué tan firme es:

| Fuente | Qué significa | Ejemplo |
|---|---|---|
| **observado** | Está en la captura | El TTL bajó de 64 a 63; la IP de origen cambió; salió por dos puertos |
| **configuración** | Lo declara el laboratorio | Puerto de acceso de la VLAN 10; regla 1 de la ACL |
| **estado** | Se leyó del equipo al iniciar y al detener la captura | Tabla de rutas, vecinos ARP, tabla MAC del switch |
| **inferido** | Lo implica el comportamiento estándar y no se puede leer en ese instante | "El switch aprende la MAC de origen en el puerto de entrada" |

## Confianza de la correlación

Para unir los saltos de un mismo paquete, minired correlaciona las observaciones de todos los
extremos. Cada salto lleva un nivel de confianza:

- **alta**: el mismo frame, sin cambios, de un extremo al siguiente (por ejemplo, a través de un switch);
- **media**: atravesó un router (cambian las MAC y baja el TTL, pero el resto coincide);
- **baja**: atravesó un NAT (cambió la dirección o el puerto);
- **sin correlacionar**: no se encontró de dónde vino. Se dibuja suelto, con borde punteado y "?".

![Modo avanzado con filtro](img/avanzado_wireshark.png){ loading=lazy }
