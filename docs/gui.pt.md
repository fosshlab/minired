# Interface web do minired

## Requisitos (VM de laboratório)

Ubuntu 24.04 com o fork do Mininet (2.3.1b4+edu.1), Open vSwitch, tcpdump, tshark e ethtool.
Para as práticas da etapa 3: `apt install frr dnsmasq-base nftables busybox curl` (não é preciso
ativar os serviços do sistema: o minired inicia suas próprias instâncias dentro de cada nó).

```bash
python3 -m venv --system-site-packages ~/.venvs/minired     # vê o pacote mininet do sistema
~/.venvs/minired/bin/pip install -e '.[pruebas]'
(cd gui && npm ci && npm run build)                          # ou copiar gui/dist já compilado
sudo ~/.venvs/minired/bin/python -m minired gui              # por padrão escuta em 127.0.0.1:8787
```

O comando mostra `http://127.0.0.1:8787/#token=…`: abra esse endereço completo no navegador da mesma
máquina (ou por túnel: `ssh -L 8787:127.0.0.1:8787 usuario@vm`).

## Idioma

A interface está em **espanhol, inglês e português**. Ao abrir, usa o idioma do navegador; o seletor
da barra superior o troca (recarrega a página e mantém o laboratório). As explicações da visão OSI e
as mensagens do servidor chegam no mesmo idioma: a interface o envia no cabeçalho `X-Idioma`. No
terminal, `minired gui` usa o idioma de `LANG` (ou de `MINIRED_IDIOMA`).

## Uso

1. Montar a rede: arrastar PC/Switch/Roteador da paleta; conectar arrastando do ponto verde de um
   equipamento até outro (a porta é atribuída sozinha). IP e gateway no painel direito.
2. **Iniciar rede**. Selecionar um PC → **Abrir terminal** (bash dentro do seu namespace).
3. **Simulação**: inicia um `tcpdump -Q in` em cada extremo de cada enlace. Executar `ping -c 1`.
4. A barra amarela reproduz o capturado passo a passo (⏮ ◀ ▶ ⏭, velocidade, filtro). Os ramos de
   uma inundação aparecem em paralelo; uma observação sem origem correlacionada é desenhada solta,
   com borda pontilhada e "?".
5. Clique em um evento ou em um envelope: camadas decodificadas pelo tshark, explicação e bytes em
   hexadecimal.
6. **Baixar PCAP**: PCAPng com uma interface por extremo, sentido "entrada" e o comentário
   `minired <observação> <pacote> <confiança>` em cada quadro.

## Práticas da etapa 3

Cada uma está no menu **Exemplos** da barra superior.

| Tema | Como se configura no painel | O que há por baixo |
|---|---|---|
| VLAN e tronco | Switch → porta: *acesso* (VLAN) ou *tronco 802.1Q* (VLANs permitidas) | `ovs-vsctl set port … tag=` / `trunks= vlan_mode=trunk` |
| Inter-VLAN | Roteador → interface → *+ subinterface VLAN* (`r1-eth0.10`) | `ip link add link … type vlan` |
| Rotas | Roteador → *+ rota estática* | `ip route`, ou `ip route` no FRR se estiver ativo |
| FRR e OSPF | Roteador → *FRRouting* e *OSPF área 0* | zebra, staticd e ospfd com `/etc/frr` e `/run/frr` privados do nó |
| DHCP, DNS, HTTP | Servidor → *Serviços*; PC → *Pedir IP por DHCP* | dnsmasq, `busybox udhcpc`, `python3 -m http.server` |
| NAT e ACL | Roteador → interface → *NAT interna/externa* e *ACL de entrada* | tabela `ip minired` do nftables no namespace do roteador |

Com a rede em execução, **Ver estado** mostra endereços, rotas, ARP, VLANs e a tabela MAC de um
switch, `show ip route` e vizinhos OSPF, regras do nftables com contadores e concessões DHCP. No
terminal: `vtysh` em um roteador com FRR e `renovar-dhcp` em um PC com DHCP.

Diferenças em relação à Cisco que vale explicar: o FRR não é o IOS (sintaxe parecida, não idêntica); a
ACL se aplica ao que entra pela interface com um *deny any* implícito no final, mas a sintaxe é a do
nftables; um tronco leva só as VLANs permitidas, todas com tag (sem VLAN nativa); o NAT é PAT
(masquerade) sobre a interface externa.

Isolamento: cada nó tem seu próprio `resolv.conf`; o FRR usa pastas privadas montadas só no
namespace do roteador (o FRR do sistema não é tocado); as regras do nftables vivem no namespace do
roteador. Ao parar a rede, todo processo que restar nos namespaces do laboratório é encerrado.

## Ferramentas estilo Packet Tracer

Na paleta, acima dos equipamentos (Esc volta a Selecionar):

| Ferramenta | Uso |
|---|---|
| ↖ Selecionar | Selecionar, mover, conectar, retângulo de seleção. |
| ✉ PDU simples | Clique no equipamento de origem e no de destino: é adicionado ao **cenário** (embaixo à direita) e, com a rede iniciada, envia-se um ping real. O IP do destino é resolvido ao vivo (também o entregue por DHCP). Cada PDU pode ser disparado de novo; mostra Sucesso ou Falhou e a hora. Com a simulação ativa, seus pacotes aparecem passo a passo. |
| ✉⚙ PDU complexo | Igual ao simples, mas ao escolher o destino abre-se um diálogo: **ICMP** (TTL, tamanho, quantidade), **TCP** ou **UDP** para uma porta (sugeridas: 80 HTTP, 53 DNS e duas fechadas). O tráfego é real e sai da origem: o TCP mostra SYN-ACK (Sucesso), RST ou nada (filtrado); o UDP, a resposta ou o ICMP "porta inalcançável"; com um TTL pequeno, qual roteador o descartou. O cenário mostra o tipo (`TCP 80`, `ICMP · TTL 1`) e a explicação do resultado. |
| 🔍 Lupa | Clique em um equipamento (rede iniciada): tabela MAC de um switch, tabelas ARP e de rotas de PCs, servidores e roteadores, lidas naquele momento. |
| 📝 Nota | Clique na tela: nota de texto (enunciados). É editada no painel direito. |

**Luzes de enlace:** com a rede em execução, cada extremo de cabo mostra o estado real da sua
interface (verde ativa, vermelha inativa; âmbar enquanto a rede inicia). Também reflete o que se faz
no terminal, por exemplo `ip link set dev pc1-eth0 down`.

**Ligar e desligar** (rede iniciada): o botão ⏻ do painel de qualquer equipamento, também de um
switch. Desligado, todas as suas interfaces ficam inativas: as luzes das duas pontas dos seus cabos
ficam vermelhas, o equipamento fica cinza, não envia nem recebe PDUs e não abre terminal nem Área de
trabalho. Ao ligá-lo, suas interfaces voltam (menos as de um enlace desativado à mão) e ele inicia sem
tabela ARP ou MAC, como recém-ligado. O projeto salvo não muda.

**Área de trabalho** (PCs e servidores, rede iniciada): *Configuração IP* (estático ou DHCP,
aplicada ao vivo; por padrão também é salva no projeto), *Prompt de comando* (o terminal) e
*Navegador web* (pede a página por HTTP a partir do PC e a mostra sem scripts).

Os PDUs do cenário e as notas são salvos no JSON do laboratório (`pdus`, `notas`). Um PDU complexo
adiciona `protocolo`, `puerto`, `ttl`, `tamano` e `cantidad`.

## Testes

```bash
~/.venvs/minired/bin/python -m pytest                 # sem root (o teste root é pulado)
(cd gui && npm test)                                  # lógica de reprodução e catálogos de tradução
sudo ~/.venvs/minired/bin/python -m pytest -m root    # na VM: Mininet, OVS, tcpdump, tshark, FRR, dnsmasq, nft
```

## Segurança

Por padrão só `127.0.0.1` (modo hospedado: veja Instalação); Host validado (DNS rebinding); token em `Authorization: Bearer` para REST e como
subprotocolo `token.<token>` nos WebSockets; Origin obrigatório nos WebSockets; sem CORS; CSP estrita.
O terminal é um shell root dentro do namespace do nó: pensado para uma VM por estudante.
