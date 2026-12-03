# minired

**Um laboratório de redes de computadores no navegador, sobre uma rede real.** Monta-se a topologia
com PCs, switches, roteadores e servidores, inicia-se uma rede [Mininet](https://github.com/mininet/mininet)
de verdade e vê-se, passo a passo, cada pacote que atravessa cada cabo: como um switch inunda um ARP,
como um roteador decide a rota, o que um NAT traduz ou o que uma ACL descarta.

![A interface em português](img/interfaz_pt.png)

## Por que minired

Simuladores didáticos como o Cisco Packet Tracer são ótimos para começar, mas modelam a rede: o que
se vê é o que o simulador decide mostrar. O Mininet, por outro lado, cria interfaces, namespaces e
bridges reais do Linux, mas é operado pela linha de comando e não mostra nada.

O minired une as duas coisas:

- **Tráfego real.** Cada pacote mostrado foi capturado com `tcpdump` nas duas pontas do cabo. Se algo
  não pôde ser correlacionado, é mostrado como tal: **nenhum pacote é inventado**.
- **A experiência do Packet Tracer.** Modo simulação com visão OSI, PDUs simples e complexos, luzes de
  enlace, Área de trabalho do PC, lupa sobre as tabelas e equipamentos que se ligam e desligam.
- **Ferramentas de verdade.** Terminal `bash` em cada equipamento, `vtysh` do FRRouting, dnsmasq,
  nftables, Open vSwitch. O que se aprende serve fora da sala de aula.
- **Em três idiomas.** A interface, as explicações de cada pacote e esta documentação estão em
  espanhol, inglês e português.
- **Aberto.** Código BSD-3-Clause, sem licenças por estudante, pensado para uma VM Linux por aluno.

## O que se pode praticar

| Tema | Exemplos |
|---|---|
| Camada 2 | ARP, aprendizado de MAC, inundação, VLANs de acesso e troncos 802.1Q |
| Camada 3 | Endereçamento, gateway, rotas estáticas, inter-VLAN (router-on-a-stick), OSPF com FRRouting |
| Serviços | DHCP, DNS e HTTP com um servidor do laboratório; o PC pede IP e navega |
| Segurança | NAT (PAT) e ACLs de entrada com nftables, com contadores visíveis |
| Diagnóstico | PDUs TCP/UDP para uma porta (SYN-ACK, RST, porta inalcançável), TTL esgotado, enlaces inativos, equipamentos desligados |

Cada prática tem um exemplo pronto no menu **Exemplos**.

<div class="grid" markdown>

![Cenário de PDU e luzes de enlace](img/luces_escenario.png){ loading=lazy }

![PDU complexo: TCP, UDP ou ICMP com TTL](img/pdu_complejo.png){ loading=lazy }

</div>

!!! note "Capturas de tela"
    A maioria das capturas deste site mostra a interface em espanhol, o idioma em que foi criada.
    A interface completa está disponível em português.

## Estado do projeto

O minired está em desenvolvimento ativo e é usado em cursos do [FOSSHLab](https://fosshlab.org). Todas
as funções têm testes automáticos, incluindo testes com root sobre uma rede Mininet real e testes de
ponta a ponta no navegador.

Ainda não há: STP, LACP, IPv6 nem edição da topologia com a rede em execução.

!!! tip "Quer participar?"
    Procuramos professores, estudantes e pesquisadores que o experimentem em aula, proponham práticas
    ou colaborem com o código. Veja [Colaborar](colaborar.md).

## Créditos

O minired usa como motor o fork educacional
[mendezgarabetti/mininet](https://github.com/mendezgarabetti/mininet) do Mininet. Os laboratórios do
curso REDES101 estão em [fosshlab/redes101](https://github.com/fosshlab/redes101). Licenças e
agradecimentos no [repositório](https://github.com/fosshlab/minired).
