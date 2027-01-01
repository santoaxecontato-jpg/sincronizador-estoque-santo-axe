#!/usr/bin/env python3
"""Só leitura: acha produtos da loja Santo Axé com NOME IDÊNTICO (só ignora espaços nas pontas/duplos).
Gera dados/duplicados.json com id, nome, SKUs, preços, estoque, publicado, fotos, criação."""
import json, os, re
import sincronizar as S
import lojas as L
from montar import listar
from relatorio_fotos_lojas import nome_txt


def main():
    origem, _ = L.carregar(json.loads(os.environ.get("SEGREDOS") or "{}"))
    api = S.Api(S.resolver_loja(origem["ref"]), origem["token"], "Santo Axé")
    grupos = {}
    prods = listar(api, "products", "id,name,variants,published,images,created_at,handle")
    for p in prods:
        chave = re.sub(r"\s+", " ", nome_txt(p.get("name")) or "").strip()
        vs = p.get("variants") or []
        grupos.setdefault(chave, []).append({
            "id": p["id"], "nome": chave, "handle": p.get("handle") if isinstance(p.get("handle"), str) else nome_txt(p.get("handle")),
            "skus": [v.get("sku") for v in vs], "precos": [v.get("price") for v in vs],
            "variacoes": [" ".join(nome_txt(x) for x in v.get("values") or []) for v in vs],
            "estoque": [v.get("stock") for v in vs], "publicado": p.get("published"),
            "fotos": len(p.get("images") or []), "criado": p.get("created_at")})
    dup = {k: v for k, v in grupos.items() if len(v) > 1}
    os.makedirs("dados", exist_ok=True)
    json.dump({"total_produtos": len(prods), "grupos": dup}, open("dados/duplicados.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(len(prods), "produtos;", len(dup), "nomes repetidos;", sum(len(v) for v in dup.values()), "produtos nesses grupos")


if __name__ == "__main__":
    main()
