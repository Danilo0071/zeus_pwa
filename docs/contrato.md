# Contrato de Codificação/Decodificação de Lições (PR #249)

## Formato

A string que representa uma lição deve seguir o padrão:
```
<erro>|<causa>|<regra>|<prova>
```

- Cada campo **não pode** ser vazio.
- O caractere **pipe (`|`)** e o **backslash (`\\`)** dentro dos campos devem ser escapados com um backslash.
  - `|` → `\|`
  - `\\` → `\\\\`
- Qualquer outra sequência de escape (ex.: `\x`) ou um backslash solitário no final da string **é erro** e deve gerar `ValueError` no decoder.

## Funções

- `agentes.codificador.codificar_licao(erro, causa, regra, prova) -> str`
  - Valida que todos os parâmetros são strings não‑vazias.
  - Aplica o escape descrito acima.
  - Junta os campos com `|`.

- `agentes.decodificador.decodificar_licao(texto) -> dict`
  - Recebe a string codificada.
  - Des‑escapa `\|` → `|` e `\\` → `\\`.
  - Verifica número de campos (exatamente 4) e ausência de campos vazios.
  - Levanta `ValueError` para escapes desconhecidos ou incompletos.

## Exemplo de entrega (N/N)

```python
from agentes.codificador import codificar_licao
from agentes.decodificador import decodificar_licao

texto = codificar_licao('erro123', 'causa com | pipe', 'regra\\especial', 'prova final')
# texto == 'erro123|causa com \| pipe|regra\\\\especial|prova final'

resultado = decodificar_licao(texto)
# resultado == {
#     'erro': 'erro123',
#     'causa': 'causa com | pipe',
#     'regra': 'regra\\especial',
#     'prova': 'prova final'
# }
```

O teste de integração verifica que `resultado` corresponde exatamente aos valores de entrada, provando que o contrato está correto (N/N).
