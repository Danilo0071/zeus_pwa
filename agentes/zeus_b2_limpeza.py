#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Zeus — limpeza semanal do B2 (REGRA B2, E-18).

O que faz (sempre):
  - lista o bucket por prefixo, paginado (máx. 200 chamadas Classe C);
  - mede e reporta: tamanho total, 20 maiores chaves, contagem por
    prefixo da denylist, e o que seria apagado/podado.

Com --aplicar (só via dispatch manual, após aprovação do Danilo na
primeira vez):
  - apaga as chaves da denylist (lixo: logs de trade, análises
    antigas, CSVs, SVGs, duplicatas memoria/<slug>_<ts>.json);
  - poda retenções: fatos_backup_* além dos 2 mais recentes,
    estudos_mercado_arquivo_AAAA-MM.json além dos 2 mais novos,
    estudo_trade/ além dos 30 mais novos (D1);
  - poda por dentro dos arquivos: pendentes sem decisão há 30 dias,
    propostas decididas há 30 dias, lembretes/alertas disparados há
    30 dias (reescreve o arquivo, não apaga o arquivo);
  - apaga autonomo/diario.json (órfão — sem leitor nem escritor),
    após baixar uma cópia por precaução.

Segurança (a mesma do portão — zeus_b2_regra):
  - nunca toca cofre/ (pode_apagar recusa);
  - nunca apaga chave de PROTEGIDAS_SEM_BACKUP sem antes copiar para
    backup_limpeza_AAAA-MM-DD/ e confirmar a leitura do backup; sem
    confirmação, aborta tudo antes de apagar qualquer coisa.

Sem --aplicar o script é só leitura (dry-run): lista o que apagaria
e sai sem tocar em nada. Uso:

    python3 agentes/zeus_b2_limpeza.py            # dry-run
    python3 agentes/zeus_b2_limpeza.py --aplicar  # apaga de verdade

Credenciais por variáveis de ambiente (as mesmas do bot):
B2_KEY_ID, B2_APP_KEY (ou B2_APPLICATION_KEY), B2_BUCKET,
B2_ENDPOINT (opcional, padrão s3.us-east-005).

Este script é SÓ do job de limpeza: nunca é importado por app.py,
bot_telegram_loop.py ou monitor_ao_vivo.py.
"""
import argparse
import json
import os
import re
import sys
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import zeus_b2_regra as regra

MAX_LIST_CALLS = 200
DIAS_LIXO = 30
RETENCAO_FATOS_BACKUP = 2
RETENCAO_MENSAIS = 2
RETENCAO_ESTUDO_TRADE = 30

ORFAO_DIARIO = "autonomo/diario.json"
CHAVE_PENDENTES = "memoria/pendentes.json"
CHAVE_PROPOSTAS = "memoria/propostas.json"
CHAVE_LEMBRETES = "memoria/lembretes.json"
CHAVE_ALERTAS = "memoria/alertas.json"

CHAVE_CEREBRO_SKILLS = "memoria/cerebro_skills.json"
CHAVE_CEREBRO_CATALOGO = "memoria/cerebro_catalogo.json"
CHAVE_CEREBRO_FALHAS = "memoria/cerebro_falhas.json"
MAX_CEREBRO_SKILLS = 100
MAX_CEREBRO_FALHAS = 50
RETENCAO_CATALOGO_DIAS = 90


def _env(nome, padrao=None):
    return os.environ.get(nome) or padrao


def _data_de(valor):
    """date a partir de epoch (int/float), ISO 'AAAA-MM-DD' ou ISO
    datetime. Devolve None quando não dá para determinar."""
    if valor is None:
        return None
    if isinstance(valor, bool):
        return None
    if isinstance(valor, (int, float)):
        try:
            return datetime.fromtimestamp(float(valor), tz=timezone.utc).date()
        except (OverflowError, OSError, ValueError):
            return None
    texto = str(valor).strip()
    if not texto:
        return None
    try:
        return datetime.fromisoformat(texto).date()
    except ValueError:
        pass
    for fmt in ("%Y-%m-%d %H:%M:%S", "%d/%m/%Y"):
        try:
            return datetime.strptime(texto, fmt).date()
        except ValueError:
            continue
    return None


def _data_entrada(entrada):
    """Data de uma entrada de pendentes/propostas/lembretes/alertas:
    tenta 'data', 'ts', 'criado_ts', 'criado_em', 'criado',
    'disparado_em', 'decidido_em', 'timestamp'."""
    if not isinstance(entrada, dict):
        return None
    for campo in ("data", "ts", "criado_ts", "criado_em", "criado",
                  "disparado_em", "decidido_em", "timestamp"):
        data = _data_de(entrada.get(campo))
        if data is not None:
            return data
    return None


class Limpeza:
    def __init__(self, s3, bucket, aplicar):
        self.s3 = s3
        self.bucket = bucket
        self.aplicar = aplicar
        self.list_calls = 0
        self.hoje = date.today()
        self.corte = self.hoje - timedelta(days=DIAS_LIXO)
        self.apagadas = []
        self.podadas_dentro = {}
        self.erros = []

    # -- listagem ------------------------------------------------------
    def listar_tudo(self):
        """Todas as chaves do bucket (paginado, máx. 200 chamadas)."""
        chaves = []
        token = None
        while True:
            if self.list_calls >= MAX_LIST_CALLS:
                raise RuntimeError(
                    "limite de %d chamadas de listagem atingido" % MAX_LIST_CALLS)
            kwargs = {"Bucket": self.bucket, "MaxKeys": 1000}
            if token:
                kwargs["ContinuationToken"] = token
            resp = self.s3.list_objects_v2(**kwargs)
            self.list_calls += 1
            for obj in resp.get("Contents", []):
                chaves.append((obj["Key"], int(obj.get("Size", 0))))
            if not resp.get("IsTruncated"):
                break
            token = resp.get("NextContinuationToken")
            if not token:
                break
        return chaves

    # -- primitivas ----------------------------------------------------
    def _baixar_json(self, chave):
        resp = self.s3.get_object(Bucket=self.bucket, Key=chave)
        return json.loads(resp["Body"].read().decode("utf-8"))

    def _gravar_json(self, chave, dados):
        corpo = json.dumps(dados, ensure_ascii=False).encode("utf-8")
        self.s3.put_object(Bucket=self.bucket, Key=chave, Body=corpo)

    def _apagar(self, chave):
        if self.aplicar:
            self.s3.delete_object(Bucket=self.bucket, Key=chave)
        self.apagadas.append(chave)

    def _backup_protegida(self, chave):
        """Copia a chave para backup_limpeza_AAAA-MM-DD/ e confirma a
        leitura do backup. Devolve True se confirmado."""
        destino = "backup_limpeza_%s/%s" % (self.hoje.isoformat(), chave)
        try:
            self.s3.copy_object(
                Bucket=self.bucket,
                CopySource={"Bucket": self.bucket, "Key": chave},
                Key=destino)
            resp = self.s3.get_object(Bucket=self.bucket, Key=destino)
            resp["Body"].read()
            print("  backup confirmado: %s -> %s" % (chave, destino))
            return True
        except Exception as exc:  # noqa: BLE001 - aborta sem apagar nada
            print("  ERRO no backup de %s: %s" % (chave, exc))
            return False

    # -- regras --------------------------------------------------------
    def _candidatas_denylist(self, chaves):
        """Chaves que a regra nega (lixo), exceto as que a allowlist
        protege e exceto cofre/ (pode_apagar já recusa)."""
        fora = []
        for chave, _tamanho in chaves:
            decisao, _motivo, _ = regra.classificar(chave)
            if decisao != "negado":
                continue
            ok, motivo = regra.pode_apagar(chave)
            if not ok:
                print("  NÃO apago %s (%s)" % (chave, motivo))
                continue
            fora.append(chave)
        return fora

    def _alem_da_retencao(self, chaves, padrao, manter):
        """Chaves que casam o padrão, ordenadas da mais nova para a
        mais velha pelo nome, além das `manter` mais novas."""
        grupo = sorted(
            (c for c, _t in chaves if padrao.match(c)), reverse=True)
        return grupo[manter:]

    def _podar_dentro_arquivo(self, chave, deve_podar):
        """Poda entradas velhas DENTRO de um arquivo JSON (lista).
        Devolve (antes, depois). Sem --aplicar, só mede."""
        try:
            dados = self._baixar_json(chave)
        except Exception as exc:  # noqa: BLE001 - arquivo ausente/ilegível
            print("  %s: não li (%s) — sem poda" % (chave, exc))
            return None
        if not isinstance(dados, list):
            print("  %s: não é lista — sem poda" % chave)
            return None
        antes = len(dados)
        mantidos = [e for e in dados if not deve_podar(e)]
        podados = antes - len(mantidos)
        if podados and self.aplicar:
            self._gravar_json(chave, mantidos)
        self.podadas_dentro[chave] = (antes, len(mantidos))
        return podados

    def _podar_lista_em_dict(self, chave, campo, manter=None, deve_podar=None):
        """Poda uma LISTA dentro de um JSON dict ({campo: [...]}).
        ``manter`` = teto por contagem (mantem os ultimos N); ou
        ``deve_podar(e)`` = predicado por entrada. Devolve (antes,
        depois). Sem --aplicar, so mede. As chaves do cerebro sao
        dicts, por isso o helper de lista pura nao serve para elas.
        """
        try:
            dados = self._baixar_json(chave)
        except Exception as exc:  # noqa: BLE001
            print("  %s: não li (%s) — sem poda" % (chave, exc))
            return None
        if not isinstance(dados, dict) or not isinstance(dados.get(campo), list):
            print("  %s: sem lista em %s — sem poda" % (chave, campo))
            return None
        lista = list(dados[campo])
        antes = len(lista)
        if manter is not None:
            mantidos = lista[-manter:]
        elif callable(deve_podar):
            mantidos = [e for e in lista if not deve_podar(e)]
        else:
            return (antes, antes)
        if len(mantidos) != antes and self.aplicar:
            dados[campo] = mantidos
            self._gravar_json(chave, dados)
        self.podadas_dentro[chave] = (antes, len(mantidos))
        return (antes, len(mantidos))

    # -- execução ------------------------------------------------------
    def executar(self, chaves):
        total_bytes = sum(t for _c, t in chaves)
        maiores = sorted(chaves, key=lambda kv: kv[1], reverse=True)[:20]
        negados_por_prefixo = {}
        for chave, _t in chaves:
            decisao, _motivo, _ = regra.classificar(chave)
            if decisao == "negado":
                prefixo = chave.split("/")[0] if "/" in chave else "(raiz)"
                negados_por_prefixo[prefixo] = \
                    negados_por_prefixo.get(prefixo, 0) + 1

        print("B2 limpeza — bucket %s" % self.bucket)
        print("  arquivos: %d | tamanho total: %.1f MB"
              % (len(chaves), total_bytes / 1024.0 / 1024.0))
        print("  chamadas de listagem: %d (máx. %d)"
              % (self.list_calls, MAX_LIST_CALLS))
        print("  20 maiores chaves:")
        for chave, tamanho in maiores:
            print("    %10.1f KB  %s" % (tamanho / 1024.0, chave))
        print("  contagem por prefixo da denylist:")
        for prefixo in sorted(negados_por_prefixo):
            print("    %-20s %d" % (prefixo, negados_por_prefixo[prefixo]))

        # 1) denylist
        apagar = self._candidatas_denylist(chaves)

        # 2) retenções (além dos N mais novos)
        apagar += self._alem_da_retencao(
            chaves, re.compile(r"^memoria/fatos_backup_.+\.json$"),
            RETENCAO_FATOS_BACKUP)
        apagar += self._alem_da_retencao(
            chaves, re.compile(
                r"^memoria/estudos_mercado_arquivo_\d{4}-\d{2}\.json$"),
            RETENCAO_MENSAIS)
        apagar += self._alem_da_retencao(
            chaves, re.compile(r"^estudo_trade/.+\.json$"),
            RETENCAO_ESTUDO_TRADE)

        # 3) órfão autonomo/diario.json (após baixar por precaução)
        chaves_set = {c for c, _t in chaves}
        if ORFAO_DIARIO in chaves_set:
            try:
                dados = self._baixar_json(ORFAO_DIARIO)
                print("  órfão %s baixado por precaução (%s)"
                      % (ORFAO_DIARIO,
                         "%d itens" % len(dados) if isinstance(dados, list)
                         else "ok"))
                apagar.append(ORFAO_DIARIO)
            except Exception as exc:  # noqa: BLE001 - não apaga sem baixar
                print("  órfão %s NÃO baixado (%s) — sem apagar"
                      % (ORFAO_DIARIO, exc))

        # 4) protegidas sem backup: backup + confirmação antes de tudo
        apagar = sorted(set(apagar))
        protegidas = [c for c in apagar if c in regra.PROTEGIDAS_SEM_BACKUP]
        if protegidas:
            print("  %d chave(s) protegida(s) no alvo — backup antes:"
                  % len(protegidas))
            for chave in protegidas:
                if not self._backup_protegida(chave):
                    print("ABORTO: backup de %s não confirmado — "
                          "nada foi apagado." % chave)
                    return 2

        print("  apagar (%d chaves):" % len(apagar))
        for chave in apagar:
            print("    %s" % chave)
        if not self.aplicar:
            print("  DRY-RUN: nada apagado. Rode com --aplicar para apagar.")
        for chave in apagar:
            self._apagar(chave)

        # 5) poda por dentro dos arquivos (pendentes/propostas/lembretes/alertas)
        corte = self.corte

        def _pendente_velho(e):
            data = _data_entrada(e)
            return data is not None and data < corte \
                and (not isinstance(e, dict) or e.get("status") in (None, "pendente"))

        def _decidido_velho(e):
            data = _data_entrada(e)
            return data is not None and data < corte \
                and isinstance(e, dict) and e.get("status") not in (None, "pendente")

        def _disparado_velho(e):
            data = _data_entrada(e)
            return data is not None and data < corte \
                and isinstance(e, dict) and e.get("status") == "disparado"

        self._podar_dentro_arquivo(CHAVE_PENDENTES, _pendente_velho)
        self._podar_dentro_arquivo(CHAVE_PROPOSTAS, _decidido_velho)
        self._podar_dentro_arquivo(CHAVE_LEMBRETES, _disparado_velho)
        self._podar_dentro_arquivo(CHAVE_ALERTAS, _disparado_velho)

        # CEREBRO — tetos do registro (mesmos numeros dos modulos).
        self._podar_lista_em_dict(CHAVE_CEREBRO_SKILLS, "skills",
                                  manter=MAX_CEREBRO_SKILLS)
        self._podar_lista_em_dict(CHAVE_CEREBRO_FALHAS, "falhas",
                                  manter=MAX_CEREBRO_FALHAS)

        def _catalogo_velho(e):
            # Sem uso ha 90 dias (ultimo_uso, ou criado_em se nunca usado).
            # Corte PROPRIO de 90 dias: self.corte e o corte de 30 dias
            # do job (DIAS_LIXO = 30, limpeza.py:54; atribuido em :118)
            # e NAO serve aqui -- com ele, entradas com 31-89 dias sem
            # uso seriam podadas, contra o modulo (RETENCAO_DIAS_SEM_USO
            # = 90) e o texto de retencao do proprio patch.
            ref = (e.get("ultimo_uso") or e.get("criado_em") or "")[:19]
            try:
                from datetime import datetime as _dt, timedelta as _td
                data = _dt.strptime(ref, "%Y-%m-%dT%H:%M:%S")
            except Exception:
                return False
            return data < (_dt.now() - _td(days=RETENCAO_CATALOGO_DIAS))
        self._podar_lista_em_dict(CHAVE_CEREBRO_CATALOGO, "ferramentas",
                                  deve_podar=_catalogo_velho)
        for chave, (antes, depois) in self.podadas_dentro.items():
            print("  %s: %d -> %d entradas%s"
                  % (chave, antes, depois,
                     "" if self.aplicar else " (dry-run, sem regravar)"))

        if self.erros:
            print("Erros (%d):" % len(self.erros))
            for erro in self.erros:
                print("  - %s" % erro)
            return 1
        print("OK — apagadas: %d | chamadas de listagem: %d"
              % (len(self.apagadas), self.list_calls))
        return 0


def main():
    parser = argparse.ArgumentParser(
        description="Limpeza semanal do B2 (REGRA B2, E-18).")
    parser.add_argument("--aplicar", action="store_true",
                        help="apaga de verdade (sem isso, só dry-run)")
    args = parser.parse_args()

    bucket = _env("B2_BUCKET")
    key_id = _env("B2_KEY_ID")
    app_key = _env("B2_APP_KEY") or _env("B2_APPLICATION_KEY")
    endpoint = _env("B2_ENDPOINT", "https://s3.us-east-005.backblazeb2.com")
    if not bucket or not key_id or not app_key:
        print("Faltam credenciais: B2_BUCKET, B2_KEY_ID e B2_APP_KEY "
              "(variáveis de ambiente).")
        return 2

    import boto3
    s3 = boto3.client(
        "s3", endpoint_url=endpoint,
        aws_access_key_id=key_id, aws_secret_access_key=app_key)
    job = Limpeza(s3, bucket, args.aplicar)
    try:
        chaves = job.listar_tudo()
    except Exception as exc:  # noqa: BLE001 - falha de listagem
        print("Falha ao listar o bucket: %s" % exc)
        return 1
    return job.executar(chaves)


if __name__ == "__main__":
    raise SystemExit(main())
