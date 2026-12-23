#!/usr/bin/env python3
"""Só leitura: exporta da loja Santo Axé nome, SKU, categorias, tags e descrição (texto) de cada variante,
para a classificação fiscal (NCM). Gera dados/catalogo_origem.json."""
import json, os, re, html
import sincronizar as S
import lojas as L
from montar import listar
from relatorio_fotos_lojas import nome_txt


def texto(h):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", nome_txt(h) or ""))).strip()


def main():
    origem, _ = L.carregar(json.loads(os.environ.get("SEGREDOS") or "{}"))
    api = S.Api(S.resolver_loja(origem["ref"]), origem["token"], "Santo Axé")
    cats = {c["id"]: nome_txt(c.get("name")) for c in listar(api, "categories")}
    out = []
    for p in listar(api, "products"):
        base = {"id": p["id"], "nome": nome_txt(p.get("name")), "descricao": texto(p.get("description"))[:1500],
                "categorias": [cats.get(c["id"] if isinstance(c, dict) else c, "") for c in p.get("categories") or []],
                "tags": p.get("tags") or "", "marca": p.get("brand") or ""}
        for v in p.get("variants") or []:
            out.append(dict(base, sku=v.get("sku") or "", variacao=" ".join(nome_txt(x) for x in v.get("values") or []),
                            peso=v.get("weight"), ean=v.get("barcode") or ""))
    os.makedirs("dados", exist_ok=True)
    json.dump(out, open("dados/catalogo_origem.json", "w", encoding="utf-8"), ensure_ascii=False)
    print(len(out), "variantes exportadas")


if __name__ == "__main__":
    main()
