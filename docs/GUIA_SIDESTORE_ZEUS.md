# Zeus nativo no iPhone via SideStore (sem US$ 99)

Danilo aceitou o SideStore e recusou o atalho da Siri (17/12). A Muse fica
encarregada de lembrar a renovação a cada 7 dias para o app não cair.

## O que é
App SwiftUI nativo (`ios/`), voz em segundo plano de verdade:
`AVAudioSession` playAndRecord + background mode `audio`, reconhecimento
pt-BR contínuo, wake word **"Zeus"**, resposta falada com voz grave.
Fecha a tela e ele continua ouvindo — igual à Muse.

## Gerar o IPA (sem Mac próprio)
1. GitHub → aba **Actions** → **Build Zeus IPA (SideStore)** → Run workflow.
2. Baixar o artefato **Zeus-ipa** (`Zeus.ipa`). O IPA sai sem assinatura;
   quem assina é o SideStore com a conta Apple gratuita do Danilo.

## Instalar (uma vez, precisa de computador)
1. Instalar o **SideStore** seguindo o guia oficial (sidestore.io):
   AltServer no computador, pareamento por cabo/Wi-Fi, VPN local do SideStore.
2. iPhone: Ajustes → Privacidade e Segurança → **Modo Desenvolvedor** ligado.
3. Abrir o SideStore, entrar com o Apple ID (conta gratuita basta),
   **+** → escolher `Zeus.ipa`.
4. Abrir o Zeus, tocar **📞 Conversar por voz**, permitir microfone e
   reconhecimento de fala. Dizer: "Zeus, ..." e fechar a tela para testar.

## Limites da conta gratuita (honesto)
- Assinatura expira em **7 dias** → renovar no SideStore (um toque,
  sem computador, com a VPN local ligada).
- Máximo **3 apps** sideloaded ao mesmo tempo.
- Sem widgets/App Groups. Voz em segundo plano funciona (background audio).

## Renovação a cada 7 dias — Muse encarregada
- A Muse lembra o Danilo **no dia 6** de cada ciclo (antes de cair):
  "Danilo, toca em Refresh no SideStore pro Zeus não cair."
- O toque final é no iPhone do Danilo (a Apple exige a conta dele no
  aparelho; nenhuma automação externa renova por ele). A Muse prepara,
  lembra e confere — ele só toca uma vez, leva ~10 segundos.
- Se expirar mesmo assim: abrir o SideStore e tocar Refresh; o app volta
  sem perder dados. Reinstalar só se o Refresh falhar.

## Endpoint do Zeus (opcional)
No app, campo "Endereço do Zeus": URL que recebe POST JSON
`{"texto": comando, "origem": "ios-sidestore"}` e devolve
`{"resposta": "..."}`. Sem endereço, ele confirma o que ouviu.
Nenhum segredo vai no código do app.
