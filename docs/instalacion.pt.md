# Instalação

O minired precisa de **root**: cria namespaces de rede, pares veth e bridges do Open vSwitch. Use-o em
uma **VM de laboratório** (uma por estudante), nunca no seu computador de trabalho.

## Requisitos

Linux (testado no **Ubuntu 24.04**) com:

- o fork do Mininet ([mendezgarabetti/mininet](https://github.com/mendezgarabetti/mininet),
  2.3.1b4+edu.1), Open vSwitch, `tcpdump`, `tshark` e `ethtool`;
- para as práticas de serviços e roteamento: `apt install frr dnsmasq-base nftables busybox curl`
  (não é preciso ativar esses serviços no sistema: o minired inicia suas próprias instâncias dentro
  de cada equipamento);
- Python 3.11 ou posterior e, para compilar a interface, Node.js 18 ou posterior.

## Instalar e executar

```bash
git clone https://github.com/fosshlab/minired && cd minired
python3 -m venv --system-site-packages ~/.venvs/minired   # para ver o pacote mininet do sistema
~/.venvs/minired/bin/pip install -e '.[pruebas]'
(cd gui && npm ci && npm run build)
sudo ~/.venvs/minired/bin/python -m minired gui
```

O último comando mostra um endereço `http://127.0.0.1:8787/#token=…`. Abra-o completo no navegador
da mesma máquina, ou do seu computador por um túnel SSH:

```bash
ssh -L 8787:127.0.0.1:8787 usuario@vm
```

A interface abre no idioma do navegador (espanhol, inglês ou português) e pode ser trocada na barra
superior. As mensagens de `minired gui` no terminal seguem o `LANG`.

## Segurança

- O servidor escuta **só em 127.0.0.1**; não há opção para expô-lo na rede.
- Cada inicialização gera um **token** aleatório, exigido na API e nos WebSockets, junto com o
  Origin. O Host é validado (contra DNS rebinding), não há CORS e a página usa uma CSP estrita.
- O terminal de cada equipamento é um shell root dentro do seu namespace.

## Testes

```bash
~/.venvs/minired/bin/python -m pytest                 # sem root (os testes root são pulados)
(cd gui && npm test)                                  # lógica da interface
sudo ~/.venvs/minired/bin/python -m pytest -m root    # na VM: Mininet, OVS, tcpdump, FRR, dnsmasq, nft
```
