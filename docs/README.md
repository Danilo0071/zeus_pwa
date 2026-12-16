# Parser JSON robusto

Este módulo (`agentes/json_parser.py`) fornece uma função `parse_response` que
lida de forma segura com respostas do agente que deveriam ser JSON. Ele
retorna um dicionário de erro detalhado quando a entrada está vazia ou
malformada, permitindo que o código chamador trate a situação sem lançar
exceções inesperadas.
