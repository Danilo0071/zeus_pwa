# Item 7: protótipo isolado CAS

NÃO É INTEGRAÇÃO NEM CORREÇÃO ATIVA. Não mesclar ou implantar. Armazenamento é simulado, não acessa R2/B2. Os callbacks dos escritores reais ainda não usam este código. `append_fact` reproduz o limite de 500 e pode descartar entradas antigas; política de retenção precisa de validação. O adaptador remoto deve aplicar ETag forte do mesmo GET e PUT com precondição atômica, sem fallback incondicional. Um resultado de timeout pode ser ambíguo e exige reconciliação. R2 e B2 não são uma transação; nenhum teste real foi executado.

Teste: `cd prototipos/item7 && python -m unittest -v test_memory_cas`
