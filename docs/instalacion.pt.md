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

- Por padrão o servidor escuta **só em 127.0.0.1**. A única exceção é o modo hospedado (abaixo),
  pensado para ficar atrás de um proxy HTTPS.
- Cada inicialização gera um **token** aleatório, exigido na API e nos WebSockets, junto com o
  Origin. O Host é validado (contra DNS rebinding), não há CORS e a página usa uma CSP estrita.
- O terminal de cada equipamento é um shell root dentro do seu namespace.

### Modo hospedado

Para servir uma VM de laboratório descartável atrás de um proxy reverso HTTPS (uma VM por
estudante e por sessão), `minired gui` aceita:

| Opção | Para quê |
|---|---|
| `--escuchar IP` | IPv4 onde escutar (padrão `127.0.0.1`). Fora do loopback imprime um aviso. |
| `--host NOME` | Valor adicional aceito no cabeçalho `Host` (repetível), p. ex. o nome atendido pelo proxy. |
| `--origen-extra URL` | Origem adicional aceita (repetível), p. ex. `https://lab.example.org`. |
| `--token-env VAR` | Lê o token dessa variável de ambiente (pelo menos 32 caracteres `A-Z a-z 0-9 - _`), não o imprime e a remove do ambiente antes de iniciar. |
| `--vence EPOCH` | Fim da sessão (segundos desde 1970). Ao chegar, a rede é parada; pedidos que alteram algo recebem 410 e a interface mostra o tempo restante e um aviso. |

```bash
sudo MINIRED_TOKEN="$TOKEN" minired gui --escuchar 10.0.0.5 --puerto 8787 \
  --host lab.example.org --origen-extra https://lab.example.org \
  --token-env MINIRED_TOKEN --vence 1767225600
```

O proxy deve repassar `Host` e `Origin` sem alterá-los e suportar WebSocket. Os cabeçalhos
`X-Forwarded-*` são ignorados. As demais proteções (token, Host, Origin, CSP) continuam iguais, e a
porta só deve ser alcançável a partir do proxy (firewall ou rede privada).

## Testes

```bash
~/.venvs/minired/bin/python -m pytest                 # sem root (os testes root são pulados)
(cd gui && npm test)                                  # lógica da interface
sudo ~/.venvs/minired/bin/python -m pytest -m root    # na VM: Mininet, OVS, tcpdump, FRR, dnsmasq, nft
```
