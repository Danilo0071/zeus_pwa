# Skill: roteador LLM (carregar sob demanda)
Curta -> Groq; complexa/codigo -> Nemotron 3 Ultra (NVIDIA);
estruturada -> Ultra/Gemini; Heretic AI Horde so ZEUS_HERETIC=1, ultimo
fallback, sem dado confidencial; Venice pago nunca default. 429/timeout:
1 retry transitorio, depois proximo provedor; circuit breaker por
provedor. Modulo: agentes/zeus_roteador_llm.py.
