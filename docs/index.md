# minired

**Laboratorio de redes de computadoras en el navegador, sobre una red real.** Se arma la topología
con PC, switches, routers y servidores, se inicia una red [Mininet](https://github.com/mininet/mininet)
de verdad y se ve, paso a paso, cada paquete que cruza cada cable: cómo un switch inunda un ARP, cómo
un router decide la ruta, qué traduce un NAT o qué descarta una ACL.

![Vista OSI: un switch inunda un ARP por todos sus puertos](img/osi_switch_arp.png)

## Por qué minired

Los simuladores didácticos como Cisco Packet Tracer son muy buenos para empezar, pero modelan la
red: lo que se ve es lo que el simulador decide mostrar. Mininet, en cambio, levanta interfaces,
namespaces y bridges reales de Linux, pero se maneja por línea de comandos y no muestra nada.

minired une las dos cosas:

- **Tráfico real.** Cada paquete que se muestra fue capturado con `tcpdump` en los dos extremos del
  cable. Si algo no se pudo correlacionar, se muestra como tal: **no se inventan paquetes**.
- **Experiencia de Packet Tracer.** Modo simulación con vista OSI, PDU simples y complejos, luces de
  enlace, Escritorio de la PC, lupa sobre las tablas y equipos que se encienden y apagan.
- **Herramientas de verdad.** Terminal `bash` en cada equipo, `vtysh` de FRRouting, dnsmasq,
  nftables, Open vSwitch. Lo que se aprende sirve fuera del aula.
- **En tres idiomas.** La interfaz, las explicaciones de cada paquete y esta documentación están en
  castellano, inglés y portugués.
- **Abierto.** Código BSD-3-Clause, sin licencias por estudiante, pensado para una VM Linux por alumno.

## Qué se puede practicar

| Tema | Ejemplos |
|---|---|
| Capa 2 | ARP, aprendizaje de MAC, inundación, VLAN de acceso y troncales 802.1Q |
| Capa 3 | Direccionamiento, gateway, rutas estáticas, inter-VLAN (router-on-a-stick), OSPF con FRRouting |
| Servicios | DHCP, DNS y HTTP con un servidor del laboratorio; la PC pide IP y navega |
| Seguridad | NAT (PAT) y ACL de entrada con nftables, con contadores visibles |
| Diagnóstico | PDU TCP/UDP a un puerto (SYN-ACK, RST, puerto inalcanzable), TTL agotado, enlaces caídos, equipos apagados |

Cada práctica tiene un ejemplo listo en el menú **Ejemplos**.

<div class="grid" markdown>

![Escenario de PDU y luces de enlace](img/luces_escenario.png){ loading=lazy }

![PDU complejo: TCP, UDP o ICMP con TTL](img/pdu_complejo.png){ loading=lazy }

</div>

## Estado del proyecto

minired está en desarrollo activo y se usa en cursos de [FOSSHLab](https://fosshlab.org). Todas las
funciones tienen pruebas automáticas, incluidas pruebas con root sobre una red Mininet real y pruebas
de punta a punta en el navegador.

Todavía no hay: STP, LACP, IPv6 ni edición de la topología con la red en marcha.

!!! tip "¿Querés sumarte?"
    Buscamos docentes, estudiantes e investigadores que lo prueben en clase, propongan prácticas o
    colaboren con el código. Mirá [Colaborar](colaborar.md).

## Créditos

minired usa como motor el fork educativo
[mendezgarabetti/mininet](https://github.com/mendezgarabetti/mininet) de Mininet. Los laboratorios
del curso REDES101 están en [fosshlab/redes101](https://github.com/fosshlab/redes101). Licencias y
agradecimientos en el [repositorio](https://github.com/fosshlab/minired).
