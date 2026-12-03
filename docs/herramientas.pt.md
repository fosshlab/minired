# Ferramentas estilo Packet Tracer

As ferramentas estão na paleta, acima dos equipamentos. **Esc** volta a Selecionar.

## PDU simples e cenário

Clique no equipamento de origem e depois no de destino: o PDU entra na lista **Cenário**, embaixo à
direita. Com a rede iniciada envia-se um ping real; o IP do destino é resolvido naquele momento
(também se foi entregue por DHCP ou mudado ao vivo). Cada linha pode ser disparada de novo e mostra
Sucesso ou Falhou e a hora. O cenário é salvo com o laboratório, então serve para deixar um enunciado
pronto.

![Cenário de PDU e luzes de enlace](img/luces_escenario.png){ loading=lazy }

## PDU complexo

Igual ao simples, mas ao escolher o destino abre-se um diálogo para escolher:

- **ICMP** com TTL, tamanho e quantidade;
- **TCP** para uma porta: SYN-ACK se há um serviço escutando, RST se não, nada se um filtro o descarta;
- **UDP** para uma porta: a resposta do serviço, ou um ICMP "porta inalcançável".

Com um **TTL pequeno**, o resultado diz qual roteador descartou o pacote. O cenário mostra o tipo
(`TCP 80`, `ICMP · TTL 1`) e a explicação do que a rede respondeu. É uma boa forma de mostrar que uma
ACL que nega ICMP não impede uma conexão HTTP.

![Diálogo do PDU complexo](img/pdu_complejo.png){ loading=lazy }

## Luzes de enlace

Com a rede em execução, cada extremo de cabo mostra o **estado real** da sua interface: verde ativa,
vermelha inativa e âmbar enquanto a rede inicia. Também reflete o que se faz no terminal, por exemplo
`ip link set dev pc1-eth0 down`. No painel de um enlace é possível **desativar e ativar** o cabo, e no
projeto um cabo pode ser marcado como **desconectado**.

## Ligar e desligar equipamentos

O botão ⏻ do painel liga ou desliga qualquer equipamento, também um switch. Desligado, todas as suas
interfaces ficam inativas: as luzes das duas pontas dos seus cabos ficam vermelhas, o equipamento
fica cinza, não envia nem recebe nada e não abre terminal nem Área de trabalho. Ao ligá-lo, inicia
sem tabela ARP ou MAC, como recém-ligado, e respeita os cabos desativados à mão.

![Servidor desligado](img/equipo_apagado.png){ loading=lazy }

## Área de trabalho do PC

PCs e servidores têm uma **Área de trabalho** como a do Packet Tracer:

- **Configuração IP**: estático ou DHCP, aplicada ao vivo. Por padrão também é salva no projeto.
- **Prompt de comando**: o terminal `bash` do equipamento.
- **Navegador web**: pede a página por HTTP a partir do PC (com seu DNS e suas rotas) e a mostra sem
  scripts.

<div class="grid" markdown>

![Configuração IP](img/escritorio_ip.png){ loading=lazy }

![Navegador web](img/navegador.png){ loading=lazy }

</div>

## Lupa

Com a rede iniciada, clique em um equipamento: **tabela MAC** de um switch (com VLAN e modo da porta),
ou **tabelas ARP e de rotas** de PCs, servidores e roteadores (com a origem de cada rota: conectada,
OSPF, estática, DHCP), lidas naquele momento.

![Lupa sobre a tabela MAC de um switch](img/lupa_mac.png){ loading=lazy }

## Notas

Clicar na tela cria uma nota de texto, útil para escrever o enunciado. É editada no painel direito e
salva com o laboratório.
