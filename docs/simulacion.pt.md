# Simulação de tráfego real

Com a rede iniciada, o botão **Simulação** inicia uma captura em cada extremo de cada cabo. Tudo o
que se vê depois (envelopes que viajam, eventos, camadas, decisões) sai dessas capturas.

!!! info "A regra do projeto: nunca se inventa um pacote"
    O minired não emula protocolos: interpreta o que de fato passou pela rede Linux. Se algo não pôde
    ser observado, ele diz ("não se observou a saída") em vez de desenhá-lo.

## Dois modos

=== "Simples (estilo Packet Tracer)"

    - Cada **envelope viaja pelo cabo e para no equipamento** que o recebe. Quando um switch inunda,
      saem vários envelopes ao mesmo tempo.
    - Rótulos no idioma da interface (espanhol, inglês ou português) e com nomes de equipamentos:
      "ARP: quem tem 10.0.0.2?", "Eco ICMP pc1 → pc2", "DHCP Discover: dc1 procura um servidor",
      "HTTP GET /".
    - Clique em um envelope ou em um evento: **visão OSI** do equipamento, com as camadas de entrada
      e de saída e as **decisões numeradas** ("o MAC de destino é broadcast: o switch inunda",
      "a tabela de rotas tem uma rota…, TTL 64 → 63", "o NAT mudou o IP de origem").
    - O tráfego de fundo (hellos do OSPF, reverificações ARP do Linux) fica oculto, com uma caixa
      para mostrá-lo.

=== "Avançado (estilo Wireshark)"

    - Lista de pacotes numerada por tempo, com filtro.
    - Árvore de camadas decodificada pelo `tshark` e bytes em hexadecimal.
    - Download de um **PCAPng** com uma interface por extremo de cabo, para abrir no Wireshark.

![Visão OSI de um NAT](img/osi_nat.png){ loading=lazy }

## De onde sai cada decisão

Cada decisão da visão OSI indica sua **fonte**, para que o estudante saiba o quão firme ela é:

| Fonte | O que significa | Exemplo |
|---|---|---|
| **observado** | Está na captura | O TTL caiu de 64 para 63; o IP de origem mudou; saiu por duas portas |
| **configuração** | Declarado pelo laboratório | Porta de acesso da VLAN 10; regra 1 da ACL |
| **estado** | Lido do equipamento ao iniciar e ao parar a captura | Tabela de rotas, vizinhos ARP, tabela MAC do switch |
| **inferido** | Implicado pelo comportamento padrão e não pode ser lido naquele instante | "O switch aprende o MAC de origem na porta de entrada" |

## Confiança da correlação

Para unir os saltos de um mesmo pacote, o minired correlaciona as observações de todos os extremos.
Cada salto tem um nível de confiança:

- **alta**: o mesmo quadro, sem mudanças, de um extremo ao seguinte (por exemplo, através de um switch);
- **média**: atravessou um roteador (os MACs mudam e o TTL cai, mas o resto coincide);
- **baixa**: atravessou um NAT (mudou o endereço ou a porta);
- **sem correlação**: não se encontrou de onde veio. É desenhado solto, com borda pontilhada e "?".

![Modo avançado com filtro](img/avanzado_wireshark.png){ loading=lazy }
