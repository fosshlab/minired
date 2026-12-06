---
title: 'minired: a browser-based computer networking lab that explains real traffic captured from a Mininet network'
tags:
  - computer networking
  - networking education
  - Mininet
  - network emulation
  - packet capture
  - OSI model
  - Python
  - TypeScript
authors:
  - name: Miguel Méndez-Garabetti
    orcid: 0000-0003-0809-8965
    affiliation: "1, 2, 3, 4"
affiliations:
  - name: FOSSHLab, Argentina
    index: 1
  - name: Universidad Nacional de Cuyo (UNCuyo), Argentina
    index: 2
  - name: Universidad Nacional de San Juan (UNSJ), Argentina
    index: 3
  - name: Universidad CAECE, Sede Mar del Plata, Argentina
    index: 4
date: 3 December 2026
bibliography: paper.bib
---

# Summary

minired is an open-source (BSD-3-Clause) networking laboratory that explains real network traffic
to students. It consists of a web interface and a local server that run inside a Linux lab virtual
machine, one per student, on top of Mininet [@lantz2010network; @handigol2012reproducible].
Students draw a topology of PCs, switches, routers and servers in the browser, start it as a real
network of namespaces, virtual Ethernet pairs and Open vSwitch [@pfaff2015ovs] bridges, and watch,
step by step, every packet that crossed every link. minired does not generate the packets it shows:
it captures them with `tcpdump` [@tcpdump] at both ends of each link, correlates them into hops and
explains each forwarding decision in an OSI-layer view that states where every piece of the
explanation comes from. The interface, the explanations and the documentation are available in
Spanish, English and Portuguese.

# Statement of need

Introductory networking courses, including those that follow the Cisco CCNA curriculum, commonly
rely on Cisco Packet Tracer [@packettracer], a simulator whose step-by-step simulation mode and
OSI view help students see what each device does with a packet
[@janitor2010visual; @frezzo2010design; @allison2022simulation; @mwansa2024enhancing]. Packet
Tracer, however, models the network: what students see is what the simulator decides to show, and
the devices are not the systems students will later operate. At the other end, Mininet brings up
real Linux network stacks, so students work with real tools, but it is driven from the command line
and offers no visual account of what happened on the wire.

minired targets instructors and students who want the pedagogical affordances of a simulation mode
on top of real network software. Students configure and troubleshoot with the tools used in
practice (`ip`, `ping`, `tcpdump`, FRRouting's `vtysh` [@frrouting], dnsmasq, nftables,
Wireshark [@wireshark]), while the interface turns the resulting traffic into an explained,
replayable sequence of events. All components are free software, so there are no per-seat licences.

# Features and technology

**Real traffic, never invented.** When the simulation is on, minired runs `tcpdump -Q in` on both
ends of every link, so each frame is recorded once, at the interface that receives it. A streaming
correlator links these observations into a graph of hops and gives each hop a confidence level:
*high* when the frame is unchanged (through a switch), *medium* across a router (new MAC addresses,
TTL minus one), *low* across a NAT, and *uncorrelated* when its origin was not found, in which case
it is drawn as a loose observation instead of being connected by guesswork. Layers are decoded with
`tshark`, and the capture can be downloaded as a PCAPng file with one interface per link end and the
correlation written as frame comments.

**An OSI view with sourced explanations.** In the *Simple* (Packet Tracer–style) mode, envelopes
travel along the links and stop at the receiving device; clicking one opens an OSI view with
numbered decisions (\autoref{fig:osi}). Each decision is labelled with its source: *observed* (in
the capture), *configuration* (declared in the lab), *state* (read from the device's routing, ARP
or MAC table when the capture started and stopped) or *inferred* (implied by standard behaviour but
not observable at that instant, such as MAC learning). An *Advanced* (Wireshark-style) mode adds
display filters, a layer tree and hexadecimal bytes.

![minired simulation mode in English showing an ICMP echo crossing a router with NAT and inbound ACLs. The OSI panel compares incoming and outgoing headers (source IP translation, TTL decrement, rewritten MAC addresses) alongside numbered decisions tagged with their evidence source.\label{fig:osi}](osi_nat.png){ width=96% }

**Packet Tracer–style tools on real traffic.** Simple PDUs (a real ping between two clicked
devices) and complex PDUs (ICMP with TTL and size, or TCP/UDP to a port, reporting SYN-ACK, RST,
port unreachable or which router dropped a packet with an expired TTL, read from the kernel's socket
error queue), a scenario list marked Successful or Failed, link lights showing the real interface
state, links that start disconnected, powering devices on and off, a per-PC Desktop (IP
configuration, command prompt, web browser), an inspector for ARP, MAC and routing tables, and a
`bash` terminal inside each device's namespace.

**Exercises.** Ready-made examples cover ARP and switching, access VLANs and 802.1Q trunks,
router-on-a-stick, static routes and OSPF with FRRouting, DHCP, DNS and HTTP served by a lab server,
and NAT (PAT) and inbound ACLs with nftables. STP, LACP and IPv6 are not yet supported.

**Technology.** The interface is written in React and TypeScript (React Flow, xterm.js); the
server uses FastAPI, with a single worker thread that owns the Mininet network because Mininet is
not thread-safe (\autoref{fig:arch}). Explanations are generated by the server in the language of
each request.

![Three-layer architecture of minired: browser interface (React Flow and xterm.js), Python/FastAPI server with security middleware, single Mininet worker thread, capture correlator and OSI interpreter, and Linux kernel namespaces with per-veth `tcpdump` capture.\label{fig:arch}](architecture.png){ width=78% }

**Deployment and safety.** Because Mininet needs root to create namespaces, veth pairs and bridges,
minired runs in a dedicated Linux lab VM (tested on Ubuntu 24.04) with the educational Mininet fork
(<https://github.com/mendezgarabetti/mininet>, 2.3.1b4+edu.1), Open vSwitch, tcpdump, tshark,
FRRouting, dnsmasq and nftables. In its default local mode, the server listens only on `127.0.0.1`
and students open it from a browser in the VM or through an SSH tunnel. An optional hosted mode
(`--escuchar`, `--host`, `--token-env`, `--vence`) lets institutions run one disposable VM per
student behind an HTTPS reverse proxy, with exact `Host` and `Origin` validation, a strict content
security policy (`wss://`), environment-supplied tokens and automatic session expiry. A public
trial deployment operated by FOSSHLab is available at <https://minired.fosshlab.org> (the separate
multi-user portal and cloud orchestration are not part of the open-source repository). Each device's
services are isolated in its namespace, and stopping the network terminates every process left in
the lab namespaces.

**Quality.** Tests run without root on recorded real captures, with root on real Mininet networks
(checking that nothing is left behind), and end to end in the browser with Playwright.

# Usage and recent experience in teaching and learning

minired is organised around short, observable tasks. An instructor opens an example or builds a
topology, writes the task as a note on the canvas and prepares a scenario of PDUs (for instance, an
ICMP ping that an ACL blocks next to an HTTP connection that it allows). Notes, scenarios and
deliberate faults, such as a link that starts disconnected, are saved with the lab as a JSON file,
so a task can be distributed and fired again after each configuration change. Students predict,
run and explain: they send the PDU, follow it hop by hop, and compare each sourced decision with
the tables they inspect or the commands they ran. The same ingredients suit troubleshooting
exercises and could support automatically checked activities, remote laboratories with one VM per
student, and research on correlated multi-point captures. Companion lab material for an
introductory course is maintained at <https://github.com/fosshlab/redes101>, and documentation at
<https://fosshlab.github.io/minired/>.

minired has been used in FOSSHLab courses; a formal evaluation of its effect on learning is future
work, as are a ready-to-use VM image with minired preinstalled and support for STP, LACP and IPv6.

# Story of the project

minired was written at FOSSHLab in stages: capture, correlation and a secure local server first,
then the Packet Tracer–style tools, the exercises and the trilingual interface. A guiding choice was
not to emulate protocols in the interface, which would create two truths (the animation and what
Linux actually does) that students could not reconcile.

# Acknowledgements

minired builds on Mininet and on the work of the FRRouting, Open vSwitch, dnsmasq, tcpdump and
Wireshark/tshark projects. The terminal-over-PTY and per-veth capture ideas were inspired by
latarc/mininet-gui. We thank FOSSHLab for supporting the project.

Generative AI tools were used to assist with software development, testing, and English language
editing of the manuscript. The author directed the design, verified all code, experiments, and
references, and takes full responsibility for the software and the content of this paper.

# References
