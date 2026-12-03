# Instalación

minired necesita **root**: crea namespaces de red, pares veth y bridges de Open vSwitch. Usalo en una
**VM de laboratorio** (una por estudiante), nunca en tu equipo de trabajo.

## Requisitos

Linux (probado en **Ubuntu 24.04**) con:

- el fork de Mininet ([mendezgarabetti/mininet](https://github.com/mendezgarabetti/mininet),
  2.3.1b4+edu.1), Open vSwitch, `tcpdump`, `tshark` y `ethtool`;
- para las prácticas de servicios y ruteo: `apt install frr dnsmasq-base nftables busybox curl`
  (no hace falta activar esos servicios en el sistema: minired lanza sus propias instancias dentro
  de cada equipo);
- Python 3.11 o posterior y, para compilar la interfaz, Node.js 18 o posterior.

## Instalar y correr

```bash
git clone https://github.com/fosshlab/minired && cd minired
python3 -m venv --system-site-packages ~/.venvs/minired   # para ver el paquete mininet del sistema
~/.venvs/minired/bin/pip install -e '.[pruebas]'
(cd gui && npm ci && npm run build)
sudo ~/.venvs/minired/bin/python -m minired gui
```

El último comando muestra una dirección `http://127.0.0.1:8787/#token=…`. Abrila completa en el
navegador de la misma máquina, o desde tu computadora con un túnel SSH:

```bash
ssh -L 8787:127.0.0.1:8787 usuario@vm
```

## Seguridad

- Por defecto el servidor escucha **solo en 127.0.0.1**. La única excepción es el modo alojado
  (abajo), pensado para quedar detrás de un proxy HTTPS.
- Cada arranque genera un **token** aleatorio, que se exige en la API y en los WebSocket, junto con
  el Origin. Se valida el Host (contra DNS rebinding), no hay CORS y la página usa una CSP estricta.
- La terminal de cada equipo es una shell root dentro de su namespace.

### Modo alojado

Para servir una VM de laboratorio descartable detrás de un proxy inverso HTTPS (una VM por
estudiante y por sesión), `minired gui` acepta:

| Opción | Para qué |
|---|---|
| `--escuchar IP` | IPv4 donde escuchar (por defecto `127.0.0.1`). Fuera de loopback imprime un aviso. |
| `--host NOMBRE` | Valor adicional aceptado en la cabecera `Host` (repetible), p. ej. el nombre que atiende el proxy. |
| `--origen-extra URL` | Origen adicional aceptado (repetible), p. ej. `https://lab.example.org`. |
| `--token-env VAR` | Toma el token de esa variable de entorno (al menos 32 caracteres `A-Z a-z 0-9 - _`), no lo imprime y la saca del entorno antes de arrancar. |
| `--vence EPOCH` | Fin de la sesión (segundos desde 1970). Al llegar se detiene la red; los pedidos que cambian algo responden 410 y la interfaz muestra el tiempo restante y el aviso. |

```bash
sudo MINIRED_TOKEN="$TOKEN" minired gui --escuchar 10.0.0.5 --puerto 8787 \
  --host lab.example.org --origen-extra https://lab.example.org \
  --token-env MINIRED_TOKEN --vence 1767225600
```

El proxy tiene que pasar `Host` y `Origin` tal como llegan, y soportar WebSocket. Las cabeceras
`X-Forwarded-*` se ignoran. Las demás protecciones (token, Host, Origin, CSP) siguen iguales, y el
puerto no debe quedar alcanzable más que desde el proxy (firewall o red privada).

## Pruebas

```bash
~/.venvs/minired/bin/python -m pytest                 # sin root (las pruebas root se saltean)
(cd gui && npm test)                                  # lógica de la interfaz
sudo ~/.venvs/minired/bin/python -m pytest -m root    # en la VM: Mininet, OVS, tcpdump, FRR, dnsmasq, nft
```
