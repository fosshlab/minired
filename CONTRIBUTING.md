# Contribuir a minired

**Español** · [English](#contributing-to-minired) · [Português](#contribuir-com-o-minired)

minired es software libre (BSD-3-Clause) y recibe contribuciones de docentes, estudiantes e
investigadores. Issues y pull requests son bienvenidos en español, inglés o portugués.

## Reportar un problema o pedir una función

Abrí un [issue](https://github.com/fosshlab/minired/issues) con:

- qué hiciste (idealmente, el laboratorio en JSON que exporta el botón **Guardar**);
- qué esperabas y qué pasó (capturas de pantalla, el mensaje de error, la salida de la terminal);
- la versión de minired, la distribución de Linux de la VM y el navegador.

## Pedir ayuda

Para dudas de uso, abrí un issue con la etiqueta *pregunta* o escribinos desde
[fosshlab.org/contacto](https://fosshlab.org/contacto/). La documentación completa está en
<https://fosshlab.github.io/minired/>.

## Proponer prácticas

Un laboratorio se comparte como el JSON que exporta **Guardar**, con su consigna (notas) y su
escenario de PDU. Abrí un issue o un pull request que lo agregue a los ejemplos.

## Enviar código

1. Abrí un issue contando qué querés hacer, así evitamos trabajo duplicado.
2. Hacé un fork y una rama. Seguí el estilo del código: nombres en castellano y comentarios breves
   que expliquen el porqué.
3. Cada cambio llega con sus pruebas:
   ```bash
   ~/.venvs/minired/bin/python -m pytest              # sin root
   (cd gui && npx tsc --noEmit && npx vitest run)     # interfaz
   sudo ~/.venvs/minired/bin/python -m pytest -m root # en una VM, si tocás la red
   ```
4. Si agregás textos visibles, escribilos en castellano dentro de `t('…')` (servidor) o `tr("…")`
   (interfaz) y sumá la traducción en `minired/idiomas/` o `gui/src/i18n/`: las pruebas fallan si
   falta alguna.
5. Abrí el pull request. Las pruebas sin root corren solas en GitHub Actions.

## Conducta

Esperamos un trato respetuoso y constructivo en issues, pull requests y cualquier espacio del
proyecto. Los mantenedores pueden moderar o cerrar intercambios que no lo sean.

---

# Contributing to minired

[Español](#contribuir-a-minired) · **English** · [Português](#contribuir-com-o-minired)

minired is free software (BSD-3-Clause) and welcomes contributions from teachers, students and
researchers. Issues and pull requests are welcome in Spanish, English or Portuguese.

- **Report a problem or request a feature:** open an [issue](https://github.com/fosshlab/minired/issues)
  with what you did (ideally the lab JSON exported with **Save**), what you expected and what
  happened (screenshots, error message, terminal output), and the minired version, VM Linux
  distribution and browser.
- **Get help:** open an issue labelled *question* or contact us at
  [fosshlab.org/contacto](https://fosshlab.org/contacto/). Documentation:
  <https://fosshlab.github.io/minired/en/>.
- **Propose exercises:** share the lab JSON exported with **Save**, with its task (notes) and PDU
  scenario, in an issue or a pull request.
- **Submit code:** open an issue first; fork and branch; follow the code style (Spanish names, short
  comments explaining the why); include tests (`python -m pytest`, `cd gui && npx tsc --noEmit &&
  npx vitest run`, and `sudo python -m pytest -m root` in a VM if you touch the network). New
  visible texts are written in Spanish inside `t('…')` / `tr("…")` with their translations in
  `minired/idiomas/` and `gui/src/i18n/`; tests fail if one is missing. Non-root tests run
  automatically on GitHub Actions.
- **Conduct:** we expect respectful, constructive interaction in every project space; maintainers
  may moderate or close exchanges that are not.

---

# Contribuir com o minired

[Español](#contribuir-a-minired) · [English](#contributing-to-minired) · **Português**

O minired é software livre (BSD-3-Clause) e recebe contribuições de professores, estudantes e
pesquisadores. Issues e pull requests são bem-vindos em espanhol, inglês ou português.

- **Relatar um problema ou pedir uma função:** abra uma [issue](https://github.com/fosshlab/minired/issues)
  com o que você fez (de preferência o JSON do laboratório exportado pelo botão **Salvar**), o que
  esperava e o que aconteceu (capturas de tela, mensagem de erro, saída do terminal), e a versão do
  minired, a distribuição Linux da VM e o navegador.
- **Pedir ajuda:** abra uma issue com o rótulo *pergunta* ou fale conosco em
  [fosshlab.org/contacto](https://fosshlab.org/contacto/). Documentação:
  <https://fosshlab.github.io/minired/pt/>.
- **Propor práticas:** compartilhe o JSON exportado por **Salvar**, com o enunciado (notas) e o
  cenário de PDU, em uma issue ou pull request.
- **Enviar código:** abra uma issue antes; faça fork e branch; siga o estilo do código (nomes em
  espanhol, comentários breves que expliquem o porquê); inclua testes (`python -m pytest`,
  `cd gui && npx tsc --noEmit && npx vitest run`, e `sudo python -m pytest -m root` em uma VM se
  mexer na rede). Textos visíveis novos são escritos em espanhol dentro de `t('…')` / `tr("…")`,
  com as traduções em `minired/idiomas/` e `gui/src/i18n/`; os testes falham se faltar alguma. Os
  testes sem root rodam sozinhos no GitHub Actions.
- **Conduta:** esperamos uma convivência respeitosa e construtiva em todos os espaços do projeto;
  os mantenedores podem moderar ou encerrar interações que não o sejam.
