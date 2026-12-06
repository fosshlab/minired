# minired

[Español](README.md) · **English** · [Português](README.pt.md) · Documentation: <https://fosshlab.github.io/minired/en/> · Try online: <https://minired.fosshlab.org>

A networking lab on top of [Mininet](https://github.com/mininet/mininet) with a web interface and a
**real traffic simulation mode**. You build the topology in the browser (PC, switch, router, server),
start a real Mininet network and, with the simulation on, every packet crossing a link is captured at
both ends, correlated and replayed step by step: you see how a switch floods an ARP out of all its
ports and how the ICMP echo goes only to its destination.

![The interface in English: OSI view of a switch flooding an ARP](docs/img/interfaz_en.png)

minired runs on the educational fork
[mendezgarabetti/mininet](https://github.com/mendezgarabetti/mininet) (2.3.1b4+edu.1).
The REDES101 course labs are at [fosshlab/redes101](https://github.com/fosshlab/redes101).

## Features

It works and is tested with root in a lab VM:

- Topology editor (PC, OVS switch without a controller, Linux router, server) with validation of
  addresses, ports and loops.
- Start and stop the network; web terminal (bash) inside each node's namespace.
- Simulation: `tcpdump -Q in` at each end of every link, correlation with branches when a switch
  floods, step-by-step playback, layers decoded by tshark and download of a PCAPng (one interface per
  end). Whatever cannot be correlated is shown as a loose observation: packets are never invented.

CCNA-style exercises (stage 3), each with a ready-made example in the **Examples** menu and a root
test that also checks nothing is left behind:

- Access VLANs and 802.1Q trunks on OVS, and inter-VLAN with router-on-a-stick (subinterfaces).
- Router with FRRouting isolated per namespace: `vtysh`, static routes and OSPF.
- Server with DHCP and DNS (dnsmasq) and HTTP; PCs that request an IP via DHCP.
- NAT (PAT) and inbound ACLs with nftables, with visible counters.

Packet Tracer–style tools: **simple PDU** (click source and destination to send a ping) and
**complex PDU** (ICMP with TTL and size, or TCP/UDP to a port: SYN-ACK, RST, port unreachable, TTL
expired) with the **scenario** list (Fire, Successful/Failed) saved with the lab; **link lights**
with the real state of each port; **powering devices on and off**; each PC's **Desktop** (live IP
Configuration, Command Prompt and Web Browser); an **inspector** for the ARP, MAC and routing tables;
**notes** on the canvas; and a **Simple** simulation view (OSI model with explained decisions) or an
**Advanced** one (Wireshark style).

The interface, the OSI view explanations and the server messages are available in **Spanish,
English and Portuguese** (selector in the top bar; by default, the browser's language).

The simulation shows each frame's VLAN tag, decodes DHCP, DNS, HTTP and OSPF and follows a packet
through a NAT (with "low" confidence). Current scope: STP, LACP, IPv6 and editing while the network
is running are not included.

## Requirements

A dedicated Linux VM or machine (tested on Ubuntu 24.04) with:

- the Mininet fork installed, Open vSwitch, tcpdump, tshark and ethtool;
- for stage 3: FRRouting (`frr`), dnsmasq, nftables, busybox and curl;
- Python 3.11 or later and, to build the interface, Node.js 18 or later.

minired needs root (it creates namespaces, veth pairs and bridges): use it in a lab VM, not on your
work machine.

## Install and run

```bash
git clone https://github.com/fosshlab/minired && cd minired
python3 -m venv --system-site-packages ~/.venvs/minired   # to see the system mininet package
~/.venvs/minired/bin/pip install -e '.[pruebas]'
(cd gui && npm ci && npm run build)
sudo ~/.venvs/minired/bin/python -m minired gui
```

The command prints `http://127.0.0.1:8787/#token=…`: open that full address in the browser of the
same machine, or from your computer through a tunnel `ssh -L 8787:127.0.0.1:8787 user@vm`.

Detailed usage, tests and how the simulation works: the documentation site, in three languages, at
<https://fosshlab.github.io/minired/en/> (source in `docs/`).

## Security

- By default the server listens **only on 127.0.0.1**. Hosted mode (to serve it behind an HTTPS
  proxy, one disposable VM per person) is enabled with explicit options: see the installation guide.
- Each start generates a random **token**: it is required on REST (`Authorization: Bearer`) and on
  WebSockets (subprotocol), together with the Origin. The Host is validated (DNS rebinding), there is
  no CORS and the page uses a strict CSP.
- The terminal is a root shell inside the node's namespace: designed for one VM per student.

## Contributing

Issues and pull requests are welcome in Spanish, English or Portuguese. The code uses Spanish names;
translations live in `gui/src/i18n/` and `minired/idiomas/`. See
[Contribute](https://fosshlab.github.io/minired/en/colaborar/).

## How to cite

If you use minired in a course, a project or a publication, the citation data is in
[CITATION.cff](CITATION.cff); GitHub shows it through the **"Cite this repository"** button.

- **Software (v0.3.0):** [![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.24886427.svg)](https://doi.org/10.5281/zenodo.24886427) *(all versions: `10.5281/zenodo.24886426`)*
- **Technical paper (preprint):** [![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.24886900.svg)](https://doi.org/10.5281/zenodo.24886900)

## License

Own code under [BSD-3-Clause](LICENSE). Credits to Mininet and other third parties in
[NOTICE](NOTICE) and [AGRADECIMIENTOS.md](AGRADECIMIENTOS.md).
