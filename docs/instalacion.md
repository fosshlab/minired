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
- Python 3.10 o posterior y, para compilar la interfaz, Node.js 18 o posterior.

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

- El servidor escucha **solo en 127.0.0.1**; no hay opción para exponerlo en la red.
- Cada arranque genera un **token** aleatorio, que se exige en la API y en los WebSocket, junto con
  el Origin. Se valida el Host (contra DNS rebinding), no hay CORS y la página usa una CSP estricta.
- La terminal de cada equipo es una shell root dentro de su namespace.

## Pruebas

```bash
~/.venvs/minired/bin/python -m pytest                 # sin root (las pruebas root se saltean)
(cd gui && npm test)                                  # lógica de la interfaz
sudo ~/.venvs/minired/bin/python -m pytest -m root    # en la VM: Mininet, OVS, tcpdump, FRR, dnsmasq, nft
```
