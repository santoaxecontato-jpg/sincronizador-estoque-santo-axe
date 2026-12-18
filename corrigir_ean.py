#!/usr/bin/env python3
"""
Corrige o código de barras (EAN/GTIN) usando dados/ean_bling.json (SKU -> EAN vindo do Bling).
Regra: só troca o EAN de variante cujo código atual está QUEBRADO ou VAZIO (ex.: "7,89E+12").
EAN válido nunca é alterado (nem na loja Santo Axé, nem na do revendedor).
Vale para a loja Santo Axé e para todas as lojas conectadas. SIMULAR=true só mostra.
"""
import json, os, re, sys, time
from concurrent.futures import ThreadPoolExecutor
import sincronizar as S
import lojas as L
import registro as RG
from montar import listar


def gtin_ok(e):
    e = (e or "").strip()
    if not re.fullmatch(r"\d{8}|\d{12,14}", e):
        return False
    d = [int(c) for c in e[:-1]][::-1]
    return (10 - sum(x * (3 if i % 2 == 0 else 1) for i, x in enumerate(d)) % 10) % 10 == int(e[-1])


def planejar(prods, mapa, original=lambda vid: None):
    """Lista (produto_id, variante_id, sku, ean_atual, ean_novo) das variantes a corrigir."""
    out = []
    for p in prods:
        for v in p.get("variants") or []:
            atual = (v.get("barcode") or "").strip()
            if gtin_ok(atual):
                continue
            sku = S.norm_sku(original(v["id"]) or v.get("sku"))
            novo = mapa.get(sku)
            if novo and gtin_ok(novo):
                out.append((p["id"], v["id"], sku, atual, novo))
    return out


def corrigir(api, plano, simular):
    ok = falhas = 0
    for i, (pid, vid, sku, atual, novo) in enumerate(plano, 1):
        if simular:
            ok += 1
            continue
        st, j = api.req("PUT", f"/products/{pid}/variants/{vid}", {"barcode": novo})
        if st in (200, 201):
            ok += 1
        else:
            falhas += 1
            print(f"  ✖ {sku}: HTTP {st} {str(j)[:120]}", flush=True)
        if i % 200 == 0:
            print(f"  … {i}/{len(plano)}", flush=True)
    return ok, falhas


def main():
    simular = os.environ.get("SIMULAR", "").lower() in ("1", "true", "sim")
    here = os.path.dirname(os.path.abspath(__file__))
    mapa = json.load(open(os.path.join(here, "dados", "ean_bling.json"), encoding="utf-8"))
    segredos = json.loads(os.environ.get("SEGREDOS") or "{}")
    origem, lojas = L.carregar(segredos)
    lojas = [l for l in lojas if l.get("ativo", True)]
    alvo = (os.environ.get("LOJA") or "TODAS").strip().upper()
    reg = RG.carregar()
    alvos = [(origem, "Santo Axé (sua loja)", True)] + [(l, l.get("titulo") or l["ref"], False) for l in lojas]
    if alvo not in ("TODAS", ""):
        alvos = [a for a in alvos if a[0]["ref"] == alvo or (alvo == "ORIGEM" and a[2])]
    print(f"{len(mapa)} SKUs com EAN do Bling. {'SIMULAÇÃO' if simular else 'GRAVANDO'}.", flush=True)

    def uma(a):
        cfg, titulo, is_origem = a
        try:
            sid = S.resolver_loja(cfg["ref"])
            api = S.Api(sid, cfg["token"], titulo)
            prods = listar(api, "products", "id,variants")
            orig = (lambda vid: None) if is_origem else (lambda vid: RG.sku_original(reg, sid, vid))
            plano = planejar(prods, mapa, orig)
            print(f"== {titulo}: {len(plano)} EANs quebrados/vazios a corrigir", flush=True)
            ok, falhas = corrigir(api, plano, simular)
            return [titulo, len(plano), ok, falhas, ""]
        except Exception as e:
            return [titulo, "", "", "", str(e)[:150]]

    # loja Santo Axé primeiro (é a base para as lojas novas), depois as dos revendedores em paralelo
    res = [uma(alvos[0])] if alvos and alvos[0][2] else []
    resto = [a for a in alvos if not a[2]]
    with ThreadPoolExecutor(max_workers=4) as ex:
        res += list(ex.map(uma, resto))
    md = ["## Correção de EAN" + (" (simulação)" if simular else ""), "",
          "| Loja | A corrigir | Corrigidos | Falhas | Erro |", "|---|---|---|---|---|"]
    md += ["| " + " | ".join(str(x) for x in r) + " |" for r in res]
    txt = "\n".join(md); print(txt)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8").write(txt + "\n")
    sys.exit(1 if any(r[4] or (r[3] or 0) for r in res) else 0)


if __name__ == "__main__":
    main()
