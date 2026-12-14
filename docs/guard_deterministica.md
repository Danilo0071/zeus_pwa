# Guarda determinística do registro de lições

A guarda é uma camada fina sobre `agentes.zeus_handler_persistencia.handler_registrar_licao`; ela não cria arquivo local, ID ou fonte, nem substitui os adaptadores do bot. O contrato real recebe `b2_baixar`, `b2_salvar` e `b2_listar`, além dos campos estruturados `problema`, `causa_raiz`, `solucao_aplicada`, `regra_preventiva`, `origem` e `resultado`.

O handler já chama o registrador real, grava através dos adaptadores B2/R2 disponíveis, recria os adaptadores para releitura por ID e compara os campos. A guarda apenas rejeita respostas que não tragam `ok=True`, id, fonte `b2`/`r2` e a mesma lição conferida. `fonte` é saída observada da releitura, não parâmetro de entrada. Se R2 não estiver configurado, a prova pode ser honestamente `fonte=b2`.

## Validação

`tests/test_zeus_guard_deterministica.py` chama o handler real, sem mocká-lo. Os backends B2/R2 de teste são fixtures in-memory, sem rede ou credenciais. Os casos cobrem gravação e releitura, B2 sem R2, falha de gravação, falha do espelho e conteúdo divergente. Isso valida o contrato do código, mas não substitui a prova comportamental do Zeus nem uma leitura real do runtime B2/R2.

Execute `python -m unittest discover -s tests -p 'test_zeus_guard_deterministica.py'` com a raiz do projeto no `PYTHONPATH`.
