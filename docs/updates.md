# Atualizações Zeus (PR #??? )

## 1. Provedores padrão
- ``DEFAULT_PROVIDERS`` agora contém apenas os provedores gratuitos **NVIDIA**, **Gemini** e **Groq**.
- A flag ``VENICE_ENABLED`` está **False** por padrão, atendendo à ordem do Danilo de que o provedor Venice não deve ser ativado automaticamente.
- Função ``get_active_providers`` devolve a lista correta de provedores ativos.

## 2. Memória durável com proveniência
- Implementado ``agentes/memory.py`` com a classe ``DurableMemory``.
- Cada registro inclui timestamp, conteúdo e campo opcional ``provenance``.
- Métodos ``add`` e ``query`` permitem inserção e filtragem por proveniência.

## 3. Scanner de candidatos
- Novo módulo ``agentes/scanner.py`` com ``scan_candidates`` que filtra candidatos
  com base em requisitos financeiros básicos (funding positivo e spread < 5%).

## 4. Testes
- Adicionado ``tests/test_zeus_config.py`` garantindo que os provedores padrão e a
  flag Venice estejam corretos.

Essas mudanças atendem às solicitações de remover Venice do caminho padrão,
fornecer memória persistente com origem rastreável e disponibilizar um utilitário
para selecionar candidatos financeiros viáveis.
