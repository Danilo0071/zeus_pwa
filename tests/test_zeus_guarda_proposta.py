import pytest
from agentes.zeus_guarda_proposta import validar_proposta

# Conjunto fictício das funções que já existem na main
FUNCOES_MAIN = {"codificar", "decodificar", "registrar_licao"}

# Diff que tenta remover uma função existente → deve falhar
DIFF_REMOCAO = """--- a/agentes/zeus_neuralese.py
+++ b/agentes/zeus_neuralese.py
@@ -10,7 +10,6 @@
-def codificar(texto):
-    return texto[::-1]
+def codificar(texto):
+    # implementação correta
+    return texto.upper()
"""

# Diff que contém persistência falsa e mock ok
DIFF_FAKE = """--- a/agentes/zeus_neuralese.py
+++ b/agentes/zeus_neuralese.py
@@ -1,5 +1,7 @@
+_licoes = {}
+ok = True
 def nova_funcao():
     pass
"""

# Diff apenas aditivo, sem violações
DIFF_ADITIVO = """--- a/agentes/zeus_neuralese.py
+++ b/agentes/zeus_neuralese.py
@@ -20,0 +21,2 @@
+def funcao_extra():
+    return 42
"""

def test_remocao_de_funcao():
    viol = validar_proposta(DIFF_REMOCAO, FUNCOES_MAIN)
    assert any("Remoção da função existente" in v for v in viol)

def test_persistencia_e_mock():
    viol = validar_proposta(DIFF_FAKE, FUNCOES_MAIN)
    assert any("Persistência falsa" in v for v in viol)
    assert any("mockada" in v for v in viol)

def test_diff_aditivo_aprovado():
    viol = validar_proposta(DIFF_ADITIVO, FUNCOES_MAIN)
    assert viol == []
