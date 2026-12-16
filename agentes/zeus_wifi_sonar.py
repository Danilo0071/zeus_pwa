"""Sonar Wi-Fi do Zeus - modulo de apoio."""
import json, os, urllib.request
from pathlib import Path

_HTML_URL = "https://raw.githubusercontent.com/Danilo0071/zeus_pwa/buffy/zeus-wifi-sonar/zeus_wifi_sonar.html"

def caminho_html():
    return str(Path(__file__).resolve().parent.parent / "zeus_wifi_sonar.html")

def html_sonar():
    p = Path(caminho_html())
    if p.exists():
        return p.read_text(encoding="utf-8")
    try:
        with urllib.request.urlopen(_HTML_URL, timeout=10) as r:
            return r.read().decode("utf-8")
    except Exception:
        return "<p>Sonar Wi-Fi: arquivo HTML nao encontrado.</p>"

def renderizar_sonar(height=720):
    try:
        import streamlit as st
        import streamlit.components.v1 as components
        components.html(html_sonar(), height=height, scrolling=False)
    except Exception:
        print("Streamlit nao disponivel.")

def consultar_sensor(url, timeout=3.0):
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

def status_hardware():
    return {
        "sensor_necessario": "ESP32 com firmware RuView ou DrWalls (CSI)",
        "celular_so": "tela de visualizacao",
        "modo_atual": "demo (simulado) ate conectar sensor",
        "url_exemplo": "http://192.168.1.50:8080/api/sonar",
    }

if __name__ == "__main__":
    print("Sonar Wi-Fi - modulo de apoio")
    print(json.dumps(status_hardware(), indent=2, ensure_ascii=False))
    print("HTML existe:", Path(caminho_html()).exists())
    print("HTML length:", len(html_sonar()))