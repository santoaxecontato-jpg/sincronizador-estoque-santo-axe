#!/usr/bin/env python3
"""Apaga da loja Santo Axé os produtos listados em dados/remover_duplicados.json (um de cada par de nome idêntico).
Antes de apagar cada um, confere que ele e o que fica ainda existem e têm o mesmo nome. SIMULAR=true só mostra."""
import json, os, re, sys
import sincronizar as S
import lojas as L
from relatorio_fotos_lojas import nome_txt


def main():
    simular = os.environ.get("SIMULAR", "").lower() in ("1", "true", "sim")
    plano = json.load(open("dados/remover_duplicados.json", encoding="utf-8"))
    origem, _ = L.carregar(json.loads(os.environ.get("SEGREDOS") or "{}"))
    api = S.Api(S.resolver_loja(origem["ref"]), origem["token"], "Santo Axé")
    n = lambda p: re.sub(r"\s+", " ", nome_txt(p.get("name")) or "").strip()
    ok = pulados = falhas = 0
    for item in plano:
        st1, a = api.req("GET", f"/products/{item['id']}")
        st2, b = api.req("GET", f"/products/{item['fica_id']}")
        if st1 != 200 or st2 != 200 or n(a) != item["nome"] or n(b) != item["nome"]:
            pulados += 1
            print(f"  ↷ pulei {item['nome']} ({item['skus']}): não confere mais (HTTP {st1}/{st2})")
            continue
        if simular:
            ok += 1
            print(f"  · apagaria {item['nome']} {item['skus']} R$ {item['preco']} — fica {item['fica_skus']} R$ {item['fica_preco']}")
            continue
        st, j = api.req("DELETE", f"/products/{item['id']}")
        if st in (200, 204):
            ok += 1
        else:
            falhas += 1
            print(f"  ✖ {item['nome']} {item['skus']}: HTTP {st} {str(j)[:120]}")
    txt = f"{'SIMULAÇÃO: ' if simular else ''}{ok} apagados, {pulados} pulados, {falhas} falhas (de {len(plano)})."
    print(txt)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        open(os.environ["GITHUB_STEP_SUMMARY"], "a").write(txt + "\n")
    sys.exit(1 if falhas else 0)


if __name__ == "__main__":
    main()
