# Como funciona

## Peças

```text
 navegador (React + React Flow + xterm.js)
     │  REST + WebSocket (token; 127.0.0.1 ou modo hospedado)
     ▼
 servidor FastAPI ──► controlador ──► worker (uma thread dona da rede Mininet)
                          │                 │
                          │                 ├─ namespaces, veth, Open vSwitch
                          │                 ├─ FRR, dnsmasq, nftables, HTTP por equipamento
                          │                 └─ terminal bash por PTY em cada namespace
                          ▼
                    sessão de captura: tcpdump -Q in em cada extremo
                          │
                          ▼
                    correlacionador ──► intérprete (visão OSI) ──► eventos ao vivo
```

- **Uma só thread controla a rede.** O Mininet não é seguro entre threads: todas as ações que mudam
  a rede passam por um *worker*. As leituras frequentes (luzes de enlace, tabelas da lupa) vão por
  fora dessa fila.
- **Isolamento por equipamento.** Cada roteador com FRR tem seus `/etc/frr` e `/run/frr` privados,
  montados só no seu namespace; cada PC tem seu `resolv.conf`; as regras do nftables vivem no
  namespace do roteador. Ao parar a rede, todo processo que restar nos namespaces do laboratório é
  encerrado.
- **Três idiomas.** Os textos são escritos em espanhol e traduzidos por catálogos indexados pelo
  texto em espanhol, tanto na interface quanto no servidor (que gera as explicações da visão OSI no
  idioma que cada pedido solicita). Os testes falham se um texto fica sem tradução.

## Captura: um salto, uma observação

Cada extremo de cada cabo executa `tcpdump -Q in`: só o que **entra** por essa interface. Assim, cada
quadro que atravessa um cabo aparece uma única vez, no equipamento que o recebe. O correlacionador
une essas observações em um grafo (quem mandou o quê para quem) com uma marca d'água de 300 ms, e
atribui a cada salto seu nível de confiança (alta, média ao atravessar um roteador, baixa ao
atravessar um NAT).

Ao iniciar e ao parar a captura tira-se um **instantâneo** do estado de cada equipamento (rotas,
endereços, vizinhos ARP e tabela MAC de cada switch). O intérprete usa esses instantâneos, a
configuração do laboratório e o observado para explicar cada decisão, indicando sempre a fonte.

## Por que não emular

Emular protocolos permitiria "parar antes de enviar", mas obriga a manter duas verdades: o que diz a
animação e o que faz o Linux. Quando divergem (reverificações ARP, NAT com conntrack, temporizadores
do OSPF), o estudante deixa de confiar nas duas. O minired escolheu mostrar só o que aconteceu,
interpretado.

## Testes

- Sem root: modelo, servidor (com uma rede falsa que reproduz capturas reais gravadas),
  correlacionador, intérprete e catálogos de tradução.
- Com root, em uma VM: cada prática sobre uma rede Mininet real, verificando também que não restem
  sobras (interfaces, processos, namespaces).
- De ponta a ponta: o Playwright controla a interface contra um servidor real, em espanhol, inglês e
  português.
