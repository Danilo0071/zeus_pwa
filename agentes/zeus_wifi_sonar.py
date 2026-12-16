"""Sonar Wi-Fi do Zeus.

Módulo de apoio para a página "Sonar Wi-Fi" do Zeus.

HONESTIDADE (leia antes de usar):
  Ver através de parede/porta com Wi-Fi exige um SENSOR ESP32 separado
  (hardware que captura CSI — Channel State Information). O celular sozinho
  não consegue. Este módulo fornece a INTERFACE de visualização (radar/sonar)
  e a integração com sensores RuView/DrWalls/ESP32 que o usuário possa ter.
  Sem sensor conectado, o sonar roda em MODO DEMO com dados simulados e
  deixa isso explícito na tela. Nenhuma imagem falsa é apresentada como real.

Uso no Streamlit (app.py):
    from agentes.zeus_wifi_sonar import renderizar_sonar, consultar_sensor
    renderizar_sonar()  # embute o HTML standalone
"""
import json
import os
import urllib.request
from pathlib import Path

_ARQUIVO_HTML = "zeus_wifi_sonar.html"


def caminho_html() -> str:
    """Caminho absoluto do HTML standalone do sonar."""
    base = Path(__file__).resolve().parent.parent
    return str(base / _ARQUIVO_HTML)


def html_sonar() -> str:
    """Conteúdo do HTML standalone do sonar."""
    p = Path(caminho_html())
    if not p.exists():
        return "<p>Sonar Wi-Fi: arquivo HTML não encontrado.</p>"
    return p.read_text(encoding="utf-8")


def renderizar_sonar(height: int = 720) -> None:
    """Renderiza o sonar no Streamlit (se disponível) ou imprime instrução."""
    try:
        import streamlit as st
        import streamlit.components.v1 as components
        components.html(html_sonar(), height=height, scrolling=False)
    except Exception:
        print("Streamlit não disponível. Abra zeus_wifi_sonar.html no navegador.")


def consultar_sensor(url: str, timeout: float = 3.0) -> dict:
    """Consulta um sensor RuView/DrWalls via HTTP GET.

    Espera resposta JSON no formato:
        {"blips": [{"angle": float, "radius": float, "strength": float, "label": str}]}

    Devolve dict com chave 'ok' (bool), 'blips' (list) e 'erro' (str, se falhar).
    Nunca levanta.
    """
    if not url:
        return {"ok": False, "blips": [], "erro": "URL vazia"}
    try:
        req = urllib.request.Request(url, headers={"Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
        data = json.loads(raw)
        blips = data.get("blips", []) if isinstance(data, dict) else []
        if not isinstance(blips, list):
            blips = []
        return {"ok": True, "blips": blips, "erro": ""}
    except Exception as e:
        return {"ok": False, "blips": [], "erro": str(e)}


def status_hardware() -> dict:
    """Status honesto sobre o que é necessário para dados reais."""
    return {
        "sensor_necessario": "ESP32 com firmware RuView ou DrWalls (CSI)",
        "celular_so": "tela de visualização",
        "modo_atual": "demo (simulado) até conectar sensor",
        "url_exemplo": "http://192.168.1.50:8080/api/sonar",
    }


if __name__ == "__main__":
    print("Sonar Wi-Fi — módulo de apoio")
    print(json.dumps(status_hardware(), indent=2, ensure_ascii=False))
    print("HTML:", caminho_html())
    print("Existe:", Path(caminho_html()).exists())
    r = consultar_sensor("")
    print("Consulta vazia:", r)