# Installation

minired needs **root**: it creates network namespaces, veth pairs and Open vSwitch bridges. Use it in
a **lab VM** (one per student), never on your work machine.

## Requirements

Linux (tested on **Ubuntu 24.04**) with:

- the Mininet fork ([mendezgarabetti/mininet](https://github.com/mendezgarabetti/mininet),
  2.3.1b4+edu.1), Open vSwitch, `tcpdump`, `tshark` and `ethtool`;
- for the services and routing exercises: `apt install frr dnsmasq-base nftables busybox curl`
  (there is no need to enable those services on the system: minired starts its own instances inside
  each device);
- Python 3.10 or later and, to build the interface, Node.js 18 or later.

## Install and run

```bash
git clone https://github.com/fosshlab/minired && cd minired
python3 -m venv --system-site-packages ~/.venvs/minired   # to see the system mininet package
~/.venvs/minired/bin/pip install -e '.[pruebas]'
(cd gui && npm ci && npm run build)
sudo ~/.venvs/minired/bin/python -m minired gui
```

The last command prints an address `http://127.0.0.1:8787/#token=…`. Open it in full in the browser
of the same machine, or from your computer through an SSH tunnel:

```bash
ssh -L 8787:127.0.0.1:8787 user@vm
```

The interface opens in the browser's language (Spanish, English or Portuguese) and can be changed
from the top bar. The terminal messages of `minired gui` follow `LANG`.

## Security

- The server listens **only on 127.0.0.1**; there is no option to expose it on the network.
- Each start generates a random **token**, required by the API and the WebSockets, together with the
  Origin. The Host is validated (against DNS rebinding), there is no CORS and the page uses a strict
  CSP.
- Each device's terminal is a root shell inside its namespace.

## Tests

```bash
~/.venvs/minired/bin/python -m pytest                 # without root (root tests are skipped)
(cd gui && npm test)                                  # interface logic
sudo ~/.venvs/minired/bin/python -m pytest -m root    # in the VM: Mininet, OVS, tcpdump, FRR, dnsmasq, nft
```
