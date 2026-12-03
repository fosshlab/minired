# Cómo funciona

## Piezas

```text
 navegador (React + React Flow + xterm.js)
     │  REST + WebSocket (token; 127.0.0.1 o modo alojado)
     ▼
 servidor FastAPI ──► controlador ──► worker (un hilo dueño de la red Mininet)
                          │                 │
                          │                 ├─ namespaces, veth, Open vSwitch
                          │                 ├─ FRR, dnsmasq, nftables, HTTP por equipo
                          │                 └─ terminal bash por PTY en cada namespace
                          ▼
                    sesión de captura: tcpdump -Q in en cada extremo
                          │
                          ▼
                    correlador ──► intérprete (vista OSI) ──► eventos en vivo
```

- **Un solo hilo maneja la red.** Mininet no es seguro entre hilos: todas las acciones que cambian
  la red pasan por un *worker*. Las lecturas frecuentes (luces de enlace, tablas de la lupa) van
  por fuera de esa cola.
- **Aislamiento por equipo.** Cada router con FRR tiene su `/etc/frr` y `/run/frr` privados,
  montados solo en su namespace; cada PC tiene su `resolv.conf`; las reglas nftables viven en el
  namespace del router. Al detener la red se termina todo proceso que quede en los namespaces del
  laboratorio.

## Captura: un salto, una observación

Cada extremo de cada cable corre `tcpdump -Q in`: solo lo que **entra** por esa interfaz. Así, cada
frame que cruza un cable aparece una sola vez, en el equipo que lo recibe. El correlador une esas
observaciones en un grafo (quién mandó qué a quién) con una marca de agua de 300 ms, y asigna a cada
salto su nivel de confianza (alta, media al cruzar un router, baja al cruzar un NAT).

Al iniciar y al detener la captura se toma una **instantánea** del estado de cada equipo (rutas,
direcciones, vecinos ARP y tabla MAC de cada switch). El intérprete usa esas instantáneas, la
configuración del laboratorio y lo observado para explicar cada decisión, indicando siempre la fuente.

## Por qué no emular

Emular protocolos permitiría "frenar antes de enviar", pero obliga a mantener dos verdades: lo que
dice la animación y lo que hace Linux. Cuando divergen (re-verificaciones ARP, NAT con conntrack,
temporizadores de OSPF), el estudiante deja de confiar en las dos. minired eligió mostrar solo lo que
pasó, interpretado.

## Pruebas

- Sin root: modelo, servidor (con una red falsa que reproduce capturas reales grabadas), correlador
  e intérprete.
- Con root, en una VM: cada práctica sobre una red Mininet real, verificando también que no queden
  restos (interfaces, procesos, namespaces).
- De punta a punta: Playwright maneja la interfaz contra un servidor real.
