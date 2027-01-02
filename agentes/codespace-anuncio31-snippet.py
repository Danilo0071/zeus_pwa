# bloco31 correcao8 — trecho p/ agentes/zeus_codespace.py
# (main/browser aplica no repo; worker nao escreve GitHub)
# Dentro de _executar_ferramenta_no_computador(dados), antes
# do return None final. Executor = computador do Zeus:
# busca anuncio aqui (IP/navegador daqui), devolve estruturado
# anuncio+preco+link+fonte; servidor so aceita direto+preco.
# Sem contornar bloqueio: login/captcha/403 = sem anuncio.
        if ferramenta == "anuncio31":
            os.environ["ZEUS_EXECUTOR31"] = "codespace"
            try:
                from agentes import zeus_app_servidor as srv
            except Exception:
                import zeus_app_servidor as srv
            texto = dados.get("texto_anuncio31") or dados.get("consulta") or ""
            resultados = srv._buscar_rank(texto) or []
            def _ok(x):
                u = str(x.get("url") or "")
                return bool(srv._link_direto31(u) and (
                    srv._preco_completo31(str(x.get("trecho") or "") + " " +
                        str(x.get("trecho_pagina") or ""))[0]
                    or srv._preco_url31(u)))
            anuncios = [dict(x, _provedor="codespace_anuncio31")
                        for x in resultados if _ok(x)]
            if len(anuncios) < 2:
                # navegador visivel do computador, sequencial,
                # max 3 paginas publicas de portal/loja
                n = srv._sem_acento(texto)
                cat = "aluguel" if re.search(
                    r"aluguel|alugar|imovel|betania|bethania|vagalume", n) else "melhor_preco"
                loc = {"categoria": cat,
                       "cidade": "ipatinga" if "ipatinga" in n else None,
                       "bairros": [x for x in ("bethania", "vagalume")
                                   if x in n or (x == "bethania" and "betania" in n)]}
                paginas = srv._paginas_diretas31(texto, loc)[:3]
                garantir_desktop()
                if not _porta_aberta(9222):
                    abrir_no_navegador("about:blank")
                    for _ in range(20):
                        if _porta_aberta(9222): break
                        time.sleep(0.5)
                from playwright.sync_api import sync_playwright
                with sync_playwright() as pw:
                    nav = pw.chromium.connect_over_cdp("http://127.0.0.1:9222")
                    ctx = nav.contexts[0] if nav.contexts else nav.new_context()
                    page = ctx.pages[0] if ctx.pages else ctx.new_page()
                    for pag in paginas:
                        if len(anuncios) >= 2: break
                        try:
                            page.goto(pag["url"], wait_until="domcontentloaded", timeout=30000)
                            page.wait_for_timeout(2000)
                            html = page.content()
                        except Exception:
                            continue
                        if re.search(r"captcha|nao sou um robo|verify you are human",
                                     html, re.I):
                            continue  # nao contorna, nao resolve captcha
                        for x in srv._extrair_anuncios31(html, pag["url"], cat):
                            if _ok(x):
                                anuncios.append(dict(x, _provedor="codespace_navegador31"))
            vistos, saida = set(), []
            for x in anuncios:
                if x.get("url") in vistos: continue
                vistos.add(x.get("url")); saida.append({
                    "titulo": str(x.get("titulo") or "")[:160],
                    "url": x.get("url"), "trecho": str(x.get("trecho") or "")[:700],
                    "fonte": x.get("fonte"), "_provedor": x.get("_provedor"),
                    "_preco": x.get("_preco"), "_preco_conferido": True})
            return {"status": "ok" if saida else "sem_anuncio",
                    "executor": "codespace", "anuncios": saida[:6],
                    "resumo": srv._anuncios_linhas31(saida)[:3500]}
