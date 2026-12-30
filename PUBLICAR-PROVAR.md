# Publicar/provar — padrão prévia perfeita + só voz nativa

Base: `editado/` do patch voz-nativa (Hefesto d80f4271). Este patch
empilha em cima dele; ou usar os arquivos de `editado/` direto.

1. Branch própria → aplicar `patch-previa-padrao.diff`
   (ContentView.swift, VozZeus.swift, preview.html, teste).
2. **Publicar também o preview.html remoto** (GitHub Pages
   `zeus-previa.html`): o ContentView carrega o remoto primeiro;
   sem isso o app continua com o guard antigo que desliga o cérebro.
3. Build IPA (Swift não compilado aqui — sem Xcode) → SideStore.
4. Provar no aparelho ANTES de chamar Danilo:
   - microfone → "temperatura de Ipatinga" → resposta da prévia
     (fetchClima) falada na voz nativa única;
   - digitar no composer → respondTo da prévia responde (não servidor);
   - falar por cima no meio → cala na hora (barge-in) e ouve a nova;
   - pergunta genérica → resposta quente da prévia perfeita.
5. Só então Danilo testa. Sem trade, sem app.py, sem gasto/segredo.
