# Voz nativa iOS — publicar e provar (Hefesto d80f4271)

Sugestão do Danilo aplicada: reconhecimento nativo iOS
(SFSpeechRecognizer pt-BR, on-device quando suporta), fala nativa
(AVSpeechSynthesizer pt-BR, voz única masculina grave, enhanced/
premium primeiro), streaming frase a frase (POST /conversa/frases,
NDJSON, flush por frase), fim de fala (final na hora; parcial
estável 900 ms / 1,4 s frase curta), barge-in (microfone cala +
cancela stream), prévia só balão (flag `__zeusVozNativa`).

## Arquivos (patch-voz-nativa.diff, base = HEAD do repo)
- `agentes/zeus_voz_nativa.py` (novo): frases, eventos, fim_de_fala
- `agentes/zeus_app_servidor.py`: rota POST /conversa/frases (auth igual)
- `ios/Zeus/Sources/VozZeus.swift`: cliente nativo completo
- `ios/Zeus/Sources/ContentView.swift`: flag + ponte config url/token
- `ios/Zeus/Sources/preview.html`: flag = só balão
- `tests/test_zeus_voz_nativa.py` (novo): 5 testes

Sem trade, sem app.py, sem gasto, sem segredo (token só o pareado
que já está no aparelho, entregue pela ponte, nunca no código).

## Publicar (janela logada)
1. Branch própria, aplicar patch, PR, merge.
2. Bot-hosting: pull + restart zeuz_bot.
3. Build iOS (SideStore): IPA novo com VozZeus/ContentView novos;
   Danilo só instala — testar só depois da prova abaixo.

## Provar antes de mandar Danilo testar
- Servidor: `python3 -m unittest tests.test_zeus_voz_nativa` 5/5.
- Streaming vivo: POST /conversa/frases autenticado com
  {"texto":"temperatura de Ipatinga"} → linha `inicio` imediata,
  depois `frase` seq 0..n com flush, `fim` com resposta inteira.
- No aparelho (só então chamar Danilo): tocar microfone, falar
  "temperatura de Ipatinga", primeira frase falada sem esperar o
  resto; tocar microfone no meio = cala na hora (barge-in); uma
  voz só, masculina pt-BR; fim de fala sem apertar nada.

## Honesto
- Swift não compilado aqui (sem Xcode/swiftc nesta máquina): prova
  local é termos + chaves balanceadas + revisão. Compilação real é
  no build do IPA — se quebrar, corrigir antes de chamar Danilo.
- Streaming é de frases da resposta pronta (LLM ainda não gera em
  token streaming): ganho é não esperar TTS de servidor nem a
  resposta inteira para começar a falar.
- Sem voz masculina pt instalada: silêncio + texto (nunca 2ª voz).
  Voz enhanced/premium pode exigir download em Ajustes do iPhone.
