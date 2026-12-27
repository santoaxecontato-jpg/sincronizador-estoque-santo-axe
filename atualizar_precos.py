#!/usr/bin/env python3
"""
Atualiza o PREÇO DE VENDA só na loja Santo Axé (ORIGEM), a partir de dados/precos.json:
  {"data": "AAAA-MM-DD", "precos": {"SKU": [preco_anterior, preco_novo]}}
Travas:
- nunca grava em loja de revendedor;
- só troca quando o preço atual da loja é igual ao preco_anterior; se alguém já mudou, não mexe e avisa;
- nunca baixa preço;
- em lista com mais de VALIDADE dias, a conferência diária só avisa, não grava;
- não envia custo de compra (o arquivo, público, só pode ter preço de venda).
Usa PATCH /products/stock-price, até 50 variantes por chamada. SIMULAR=true só mostra.
"""
import datetime, json, os, sys
import sincronizar as S
import lojas as L

VALIDADE = 30


def planejar(prods, precos):
    mapa = {S.norm_sku(k): v for k, v in precos.items()}
    upd, ja, divergentes, achados = [], [], [], set()
    for p in prods:
        for v in p.get("variants") or []:
            sku = S.norm_sku(v.get("sku"))
            if sku not in mapa:
                continue
            achados.add(sku)
            de, para = mapa[sku]
            try: atual = round(float(v.get("price")), 2)
            except (TypeError, ValueError): atual = None
            if atual is not None and abs(atual - para) < 0.005:
                ja.append(sku)
            elif atual is None or abs(atual - de) >= 0.005 or para <= de:
                divergentes.append((sku, de, atual, para))
            else:
                upd.append({"sku": sku, "produto": p["id"], "variante": v["id"], "location_id": None,
                            "para": None, "preco": para, "preco_de": atual})
    return upd, ja, divergentes, sorted(set(mapa) - achados)


def main():
    simular = os.environ.get("SIMULAR", "true").lower() not in ("0", "false", "nao", "não")
    here = os.path.dirname(os.path.abspath(__file__))
    d = json.load(open(os.path.join(here, "dados", "precos.json"), encoding="utf-8"))
    idade = (datetime.date.today() - datetime.date.fromisoformat(d["data"])).days
    if os.environ.get("GITHUB_EVENT_NAME") == "schedule" and idade > VALIDADE:
        print(f"Lista com {idade} dias: só conferência."); simular = True
    origem, _ = L.carregar(json.loads(os.environ.get("SEGREDOS") or "{}"))
    api = S.Api(S.resolver_loja(origem["ref"]), origem["token"], "Santo Axé")
    upd, ja, div, fora = planejar(S.listar_produtos(api, "id,variants"), d["precos"])
    ok, falhas = (0, []) if simular else S.aplicar(api, upd)
    md = [f"## Preços de {d['data']}" + (" (simulação)" if simular else ""), "",
          f"- Na lista: {len(d['precos'])}", f"- A mudar: {len(upd)}", f"- Gravados: {ok}",
          f"- Já estavam certos: {len(ja)}", f"- Com outro preço na loja, não mexi: {len(div)}",
          f"- SKU que não está na loja: {len(fora)}", f"- Falhas: {len(falhas)}", ""]
    md += [f"- {s}: esperado {a:.2f}, na loja {b}, novo {c:.2f}" for s, a, b, c in div]
    md += [f"- fora da loja: {', '.join(fora)}"] if fora else []
    md += [f"- falha {s}: {m}" for s, m in falhas[:30]]
    md += ["", "| SKU | De | Para |", "|---|---|---|"] + [f"| {u['sku']} | {u['preco_de']:.2f} | {u['preco']:.2f} |" for u in upd]
    txt = "\n".join(md); print(txt)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8").write(txt + "\n")
    sys.exit(1 if falhas else 0)


if __name__ == "__main__":
    main()
