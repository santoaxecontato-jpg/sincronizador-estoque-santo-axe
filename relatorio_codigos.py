#!/usr/bin/env python3
"""
Relatório (só leitura): SKU, nome e código de barras (EAN) de cada variante da loja Santo Axé,
e, em cada loja de revendedor, quantas variantes com SKU da Santo Axé estão SEM código de barras.
Gera dados/codigos_barras.json. Não altera nada.
"""
import json, os, sys
import sincronizar as S
import lojas as L
from montar import listar
from relatorio_fotos_lojas import nome_txt
from concurrent.futures import ThreadPoolExecutor


def variantes(api):
    out = []
    for p in listar(api, "products", "id,name,variants"):
        for v in p.get("variants") or []:
            vals = " ".join(nome_txt(x) for x in v.get("values") or [])
            out.append({"sku": v.get("sku") or "", "ean": (v.get("barcode") or "").strip(),
                        "nome": (nome_txt(p.get("name")) + (" " + vals if vals else "")).strip()})
    return out


def main():
    segredos = json.loads(os.environ.get("SEGREDOS") or "{}")
    origem, lojas = L.carregar(segredos)
    lojas = [l for l in lojas if l.get("ativo", True)]
    sid = S.resolver_loja(origem["ref"])
    orig = variantes(S.Api(sid, origem["token"], "Santo Axé"))
    skus = {S.norm_sku(v["sku"]) for v in orig if v["sku"]}
    print(f"Santo Axé: {len(orig)} variantes, {sum(1 for v in orig if v['ean'])} com código de barras", flush=True)

    def uma(l):
        t = l.get("titulo") or l["ref"]
        try:
            vs = variantes(S.Api(S.resolver_loja(l["ref"]), l["token"], t))
            sa = [v for v in vs if S.norm_sku(v["sku"]) in skus]
            return {"loja": t, "variantes": len(vs), "da_santo_axe": len(sa),
                    "sem_ean": sum(1 for v in sa if not v["ean"])}
        except Exception as e:
            return {"loja": t, "erro": str(e)[:200]}

    with ThreadPoolExecutor(max_workers=4) as ex:
        res_lojas = list(ex.map(uma, lojas))
    os.makedirs("dados", exist_ok=True)
    with open("dados/codigos_barras.json", "w", encoding="utf-8") as f:
        json.dump({"origem": orig, "lojas": res_lojas}, f, ensure_ascii=False)
    for r in res_lojas:
        print(r, flush=True)


if __name__ == "__main__":
    main()
