#!/usr/bin/env python3
"""
Relatório: produtos SEM FOTO na loja Santo Axé e em cada loja de revendedor conectada.
Gera relatorio_sem_foto.json (lido para montar a planilha) e um resumo na página da execução.
Só lê; não altera nada.
"""
import json, os, sys
import sincronizar as S
import lojas as L
from montar import listar
from concurrent.futures import ThreadPoolExecutor


def nome_txt(n):
    if isinstance(n, dict):
        return n.get("pt") or n.get("es") or next(iter(n.values()), "")
    return n or ""


def sem_foto(api):
    prods = listar(api, "products", "id,name,variants,images,published,handle")
    out = []
    for p in prods:
        if p.get("images"):
            continue
        skus = [v.get("sku") for v in p.get("variants") or [] if v.get("sku")]
        h = p.get("handle")
        out.append({"id": p["id"], "nome": nome_txt(p.get("name")), "skus": skus,
                    "publicado": p.get("published"), "handle": nome_txt(h) if h else ""})
    return len(prods), out


def main():
    segredos = json.loads(os.environ.get("SEGREDOS") or "{}")
    origem, lojas = L.carregar(segredos)
    lojas = [l for l in lojas if l.get("ativo", True)]
    here = os.path.dirname(os.path.abspath(__file__))
    mapa = json.load(open(os.path.join(here, "fotos.json"), encoding="utf-8"))
    res = {"mapa_github": sorted(mapa), "lojas": []}

    def uma(l, titulo):
        try:
            sid = S.resolver_loja(l["ref"])
            total, lista = sem_foto(S.Api(sid, l["token"], titulo))
            print(f"  {titulo}: {total} produtos, {len(lista)} sem foto", flush=True)
            return {"loja": titulo, "id": sid, "total": total, "sem_foto": lista}
        except Exception as e:
            print(f"  ✖ {titulo}: {e}", flush=True)
            return {"loja": titulo, "id": l["ref"], "erro": str(e)[:200]}

    alvos = [(origem, "Santo Axé (sua loja)")] + [(l, l.get("titulo") or l["ref"]) for l in lojas]
    with ThreadPoolExecutor(max_workers=4) as ex:
        res["lojas"] = list(ex.map(lambda a: uma(*a), alvos))
    with open("relatorio_sem_foto.json", "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False)
    md = ["## Produtos sem foto", "", "| Loja | Produtos | Sem foto |", "|---|---|---|"]
    md += [f"| {r['loja']} | {r.get('total','')} | {len(r.get('sem_foto', [])) if 'sem_foto' in r else 'erro: ' + r.get('erro','')} |" for r in res["lojas"]]
    txt = "\n".join(md); print(txt)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8").write(txt + "\n")
    sys.exit(1 if any("erro" in r for r in res["lojas"]) else 0)


if __name__ == "__main__":
    main()
