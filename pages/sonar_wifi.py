"""Sonar Wi-Fi — página do Zeus (Streamlit multi-page).

Esta página aparece automaticamente na sidebar do Streamlit como "Sonar Wi-Fi"
porque está na pasta pages/. Renderiza o sonar (radar) via components.html.

Honestidade: ver através de parede exige sensor ESP32 (hardware separado).
Sem sensor, o sonar roda em modo demo (simulado, claramente marcado).
"""
import sys
import os

# Garante que agentes/ está no path (Streamlit Cloud roda a partir da raiz)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import streamlit as st
import streamlit.components.v1 as components

st.set_page_config(page_title="Zeus — Sonar Wi-Fi", page_icon="📡", layout="wide")

st.title("📡 Sonar Wi-Fi")
st.caption("Presença e localização via sinal Wi-Fi — Zeus")

st.warning(
    "⚠️ **Honestidade:** ver pessoas através de parede/porta com Wi-Fi exige um "
    "**sensor ESP32** (hardware separado, ~US$ 5-8) capturando CSI. "
    "O celular sozinho não consegue. Sem sensor, o sonar roda em **modo demo** "
    "(simulado, claramente marcado). Nenhuma imagem falsa é apresentada como real."
)

try:
    from agentes.zeus_wifi_sonar import html_sonar, status_hardware, consultar_sensor
    components.html(html_sonar(), height=780, scrolling=False)

    st.markdown("---")
    st.subheader("🔌 Conectar sensor real")
    url = st.text_input("URL do sensor (RuView/DrWalls)", placeholder="http://192.168.1.50:8080/api/sonar")
    if st.button("Testar conexão"):
        r = consultar_sensor(url)
        if r["ok"]:
            st.success(f"Sensor OK — {len(r['blips'])} blip(s) recebido(s).")
        else:
            st.error(f"Falha: {r['erro']}")

    with st.expander("ℹ️ Status do hardware"):
        st.json(status_hardware())
except Exception as e:
    st.error(f"Sonar indisponível: {e}")
    st.code("Abra zeus_wifi_sonar.html no navegador.", language="text")
