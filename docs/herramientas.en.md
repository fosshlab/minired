# Packet Tracer–style tools

The tools are in the palette, above the devices. **Esc** goes back to Select.

## Simple PDU and scenario

Click the source device and then the destination: the PDU goes into the **Scenario** list, at the
bottom right. With the network started a real ping is sent; the destination IP is resolved at that
moment (also if it was handed out by DHCP or changed live). Each row can be fired again and shows
Successful or Failed and the time. The scenario is saved with the lab, so it is useful to leave a
task ready.

![PDU scenario and link lights](img/luces_escenario.png){ loading=lazy }

## Complex PDU

Like the simple one, but choosing the destination opens a dialog to pick:

- **ICMP** with TTL, size and count;
- **TCP** to a port: SYN-ACK if a service is listening, RST if not, nothing if a filter drops it;
- **UDP** to a port: the service's response, or an ICMP "port unreachable".

With a **small TTL**, the result says which router dropped the packet. The scenario shows the type
(`TCP 80`, `ICMP · TTL 1`) and the explanation of what the network answered. It is a good way to
show that an ACL denying ICMP does not stop an HTTP connection.

![Complex PDU dialog](img/pdu_complejo.png){ loading=lazy }

## Link lights

With the network running, each cable end shows the **real state** of its interface: green up, red
down and amber while the network starts. It also reflects what is done in the terminal, for example
`ip link set dev pc1-eth0 down`. From a link's panel the cable can be **brought down and up**, and in
the design a cable can be marked as **disconnected**.

## Powering devices on and off

The ⏻ button in the panel powers any device on or off, a switch included. Powered off, all its
interfaces are down: the lights at both ends of its cables turn red, the device turns gray, it
neither sends nor receives anything and it opens no terminal or Desktop. When powered on it starts
with no ARP or MAC table, as if just switched on, and it respects the cables brought down by hand.

![Powered-off server](img/equipo_apagado.png){ loading=lazy }

## PC Desktop

PCs and servers have a **Desktop** like Packet Tracer's:

- **IP Configuration**: static or DHCP, applied live. By default it is also saved in the design.
- **Command Prompt**: the device's `bash` terminal.
- **Web Browser**: requests the page over HTTP from the PC (with its DNS and its routes) and shows it
  without scripts.

<div class="grid" markdown>

![IP Configuration](img/escritorio_ip.png){ loading=lazy }

![Web Browser](img/navegador.png){ loading=lazy }

</div>

## Inspect

With the network started, click a device: a switch's **MAC table** (with VLAN and port mode), or the
**ARP and routing tables** of PCs, servers and routers (with the origin of each route: connected,
OSPF, static, DHCP), read at that moment.

![Inspecting a switch's MAC table](img/lupa_mac.png){ loading=lazy }

## Notes

Clicking the canvas creates a text note, useful to write the task. It is edited in the right panel
and saved with the lab.
