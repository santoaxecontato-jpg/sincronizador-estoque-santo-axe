"""
Memória do robô (arquivo dados/registro.json, versionado no repositório privado).

- skus_santo_axe: todos os SKUs que já existiram na loja Santo Axé. Se um deles sumir da Santo Axé,
  o sincronizador zera o estoque nas lojas dos revendedores (fica "Esgotado").
- lojas[<id>]["variantes"]: variant_id -> SKU original, para cada produto que o robô criou naquela loja.
  Serve para: (1) nunca criar o mesmo produto de novo, mesmo se o revendedor mudar o SKU ou apagar o produto;
  (2) continuar sincronizando o estoque pelo SKU original, mesmo que o revendedor tenha alterado o SKU.
"""
import json, os

ARQ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dados", "registro.json")


def carregar(arq=None):
    try:
        with open(arq or ARQ, encoding="utf-8") as f:
            r = json.load(f)
    except (FileNotFoundError, ValueError):
        r = {}
    r.setdefault("skus_santo_axe", [])
    r.setdefault("lojas", {})
    return r


def salvar(r, arq=None):
    arq = arq or ARQ
    os.makedirs(os.path.dirname(arq), exist_ok=True)
    r["skus_santo_axe"] = sorted(set(r["skus_santo_axe"]))
    tmp = arq + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(r, f, ensure_ascii=False, indent=1, sort_keys=True)
    os.replace(tmp, arq)


def loja(r, store_id):
    return r["lojas"].setdefault(str(store_id), {"variantes": {}})


def skus_criados(r, store_id):
    return set(loja(r, store_id)["variantes"].values())


def sku_original(r, store_id, variant_id):
    return r["lojas"].get(str(store_id), {}).get("variantes", {}).get(str(variant_id))
