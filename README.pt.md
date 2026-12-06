# minired

[Español](README.md) · [English](README.en.md) · **Português** · Documentação: <https://fosshlab.github.io/minired/pt/> · Testar on-line: <https://minired.fosshlab.org>

Um laboratório de redes sobre o [Mininet](https://github.com/mininet/mininet) com interface web e
**modo de simulação de tráfego real**. Monta-se a topologia no navegador (PC, switch, roteador,
servidor), inicia-se uma rede Mininet de verdade e, com a simulação ativa, cada pacote que atravessa
um enlace é capturado nas duas pontas, correlacionado e reproduzido passo a passo: vê-se como um
switch inunda um ARP por todas as suas portas e como o eco ICMP vai só para o seu destino.

![A interface em português](docs/img/interfaz_pt.png)

O minired usa como motor o fork educacional
[mendezgarabetti/mininet](https://github.com/mendezgarabetti/mininet) (2.3.1b4+edu.1).
Os laboratórios do curso REDES101 estão em [fosshlab/redes101](https://github.com/fosshlab/redes101).

## Funcionalidades

Funciona e está testado com root em uma VM de laboratório:

- Editor de topologia (PC, switch OVS sem controlador, roteador Linux, servidor) com validação de
  endereços, portas e laços.
- Iniciar e parar a rede; terminal web (bash) dentro do namespace de cada nó.
- Simulação: `tcpdump -Q in` em cada extremo de cada enlace, correlação com ramos quando um switch
  inunda, reprodução passo a passo, camadas decodificadas pelo tshark e download de um PCAPng (uma
  interface por extremo). O que não pode ser correlacionado aparece como observação solta: nenhum
  pacote é inventado.

Práticas no estilo CCNA (etapa 3), cada uma com um exemplo pronto no menu **Exemplos** e um teste
com root que também verifica que não restam sobras:

- VLANs de acesso e troncos 802.1Q no OVS, e inter-VLAN com router-on-a-stick (subinterfaces).
- Roteador com FRRouting isolado por namespace: `vtysh`, rotas estáticas e OSPF.
- Servidor com DHCP e DNS (dnsmasq) e HTTP; PCs que pedem IP por DHCP.
- NAT (PAT) e ACLs de entrada com nftables, com contadores visíveis.

Ferramentas no estilo Packet Tracer: **PDU simples** (clique na origem e no destino envia um ping) e
**PDU complexo** (ICMP com TTL e tamanho, ou TCP/UDP para uma porta: SYN-ACK, RST, porta
inalcançável, TTL esgotado) com a lista de **cenário** (Disparar, Sucesso/Falhou) que é salva com o
laboratório; **luzes de enlace** com o estado real de cada porta; **ligar e desligar equipamentos**;
**Área de trabalho** de cada PC (Configuração IP ao vivo, Prompt de comando e Navegador web); **lupa**
com as tabelas ARP, MAC e de rotas; **notas** na tela; e visão de simulação **Simples** (modelo OSI
com as decisões explicadas) ou **Avançada** (estilo Wireshark).

A interface, as explicações da visão OSI e as mensagens do servidor estão em **espanhol, inglês e
português** (seletor na barra superior; por padrão, o idioma do navegador).

A simulação mostra a tag VLAN de cada quadro, decodifica DHCP, DNS, HTTP e OSPF e segue um pacote
através de um NAT (com confiança "baixa"). Escopo atual: não inclui STP, LACP, IPv6 nem edição com
a rede em execução.

## Requisitos

Uma VM ou máquina Linux dedicada (testado no Ubuntu 24.04) com:

- o fork do Mininet instalado, Open vSwitch, tcpdump, tshark e ethtool;
- para a etapa 3: FRRouting (`frr`), dnsmasq, nftables, busybox e curl;
- Python 3.11 ou posterior e, para compilar a interface, Node.js 18 ou posterior.

O minired precisa de root (cria namespaces, veth e bridges): use-o em uma VM de laboratório, não no
seu computador de trabalho.

## Instalar e executar

```bash
git clone https://github.com/fosshlab/minired && cd minired
python3 -m venv --system-site-packages ~/.venvs/minired   # para ver o pacote mininet do sistema
~/.venvs/minired/bin/pip install -e '.[pruebas]'
(cd gui && npm ci && npm run build)
sudo ~/.venvs/minired/bin/python -m minired gui
```

O comando mostra `http://127.0.0.1:8787/#token=…`: abra esse endereço completo no navegador da mesma
máquina, ou do seu computador com um túnel `ssh -L 8787:127.0.0.1:8787 usuario@vm`.

Uso detalhado, testes e funcionamento da simulação: o site de documentação, em três idiomas, em
<https://fosshlab.github.io/minired/pt/> (fonte em `docs/`).

## Segurança

- Por padrão o servidor escuta **só em 127.0.0.1**. O modo hospedado (para servi-lo atrás de um
  proxy HTTPS, uma VM descartável por pessoa) é ativado com opções explícitas: veja a instalação.
- Cada inicialização gera um **token** aleatório: é exigido no REST (`Authorization: Bearer`) e no
  WebSocket (subprotocolo), junto com o Origin. O Host é validado (DNS rebinding), não há CORS e a
  página usa uma CSP estrita.
- O terminal é um shell root dentro do namespace do nó: pensado para uma VM por estudante.

## Contribuir

Issues e pull requests são bem-vindos em espanhol, inglês ou português. O código usa nomes em
espanhol; as traduções ficam em `gui/src/i18n/` e `minired/idiomas/`. Veja
[Colaborar](https://fosshlab.github.io/minired/pt/colaborar/).

## Como citar

Se você usa o minired em um curso, um trabalho ou uma publicação, os dados para citá-lo estão em
[CITATION.cff](CITATION.cff); o GitHub os mostra com o botão **"Cite this repository"**.

- **Software (v0.3.0):** [![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.24886427.svg)](https://doi.org/10.5281/zenodo.24886427) *(todas as versões: `10.5281/zenodo.24886426`)*
- **Artigo técnico (preprint):** [![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.24886900.svg)](https://doi.org/10.5281/zenodo.24886900)

## Licença

Código próprio sob [BSD-3-Clause](LICENSE). Créditos ao Mininet e a outros terceiros em
[NOTICE](NOTICE) e [AGRADECIMIENTOS.md](AGRADECIMIENTOS.md).
