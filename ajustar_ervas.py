#!/usr/bin/env python3
"""
Ajuste pedido em 23/12/2026, só na loja Santo Axé:
- pacotinho de erva unitário (nome com "ERVA PACOTINHO"/"ERVA EM PACOTINHO", sem cartela) com preço R$ 3,76:
  peso 0,003 kg e "Peso aproximado: 2 a 5 g" na descrição;
- cartela do mesmo produto (mesmo SKU base, nome com "CT C/" ou "cartela"): peso 0,040 kg e "Peso aproximado: 40 g".
Não mexe em mais nada. SIMULAR=true só mostra.
"""
import json, os, re, sys
import sincronizar as S
import lojas as L
from montar import listar
from relatorio_fotos_lojas import nome_txt

ERVA = re.compile(r"ERVA (EM )?PACOTINHO", re.I)
CART = re.compile(r"\bCT\b|CARTELA", re.I)
PESO = re.compile(r"(Peso aproximado:?)((?:\s|&nbsp;|<[^>]{0,80}>)*)[\d.,]+(?:\s|&nbsp;)*(?:a(?:\s|&nbsp;)*[\d.,]+(?:\s|&nbsp;)*)?(?:g|kg|gr|gramas)\b", re.I)


def base(sku):
    return re.sub(r"-\d{2}$", "", S.norm_sku(sku))


def novo_desc(d, txt):
    f = lambda t: PESO.sub(lambda m: m.group(1) + (m.group(2) or " ") + txt, t or "")
    return f(d) if isinstance(d, str) else {k: f(v) for k, v in (d or {}).items()}


def main():
    simular = os.environ.get("SIMULAR", "").lower() in ("1", "true", "sim")
    origem, _ = L.carregar(json.loads(os.environ.get("SEGREDOS") or "{}"))
    api = S.Api(S.resolver_loja(origem["ref"]), origem["token"], "Santo Axé")
    prods = [p for p in listar(api, "products") if ERVA.search(nome_txt(p.get("name")))]
    unit, cart = {}, []
    for p in prods:
        n = nome_txt(p.get("name"))
        for v in p.get("variants") or []:
            if CART.search(n):
                cart.append((p, v))
            else:
                unit.setdefault(base(v.get("sku")), []).append((p, v))
    alvo_u = {b: lst for b, lst in unit.items() if any(abs(float(v.get("price") or 0) - 3.76) < 0.005 for _, v in lst)}
    fora = sorted({(nome_txt(p['name']), v.get('price')) for b, lst in unit.items() if b not in alvo_u for p, v in lst})
    alvo_c = [(p, v) for p, v in cart if base(v.get("sku")) in alvo_u]
    print(f"{len(prods)} produtos de erva em pacotinho. Unitários a R$ 3,76: {len(alvo_u)}. Cartelas desses: {len(alvo_c)}.")
    print("Unitários com outro preço (não alterados):", fora)
    feitos = falhas = 0
    descs = {}
    for lst, peso, txt in [([pv for l in alvo_u.values() for pv in l if abs(float(pv[1].get('price') or 0) - 3.76) < 0.005], "0.003", "2 a 5 g"), (alvo_c, "0.040", "40 g")]:
        for p, v in lst:
            if simular:
                feitos += 1
                continue
            st, j = api.req("PUT", f"/products/{p['id']}/variants/{v['id']}", {"weight": peso})
            ok = st in (200, 201)
            if p["id"] not in descs:
                nd = novo_desc(p.get("description"), txt)
                if nd != p.get("description"):
                    st2, j2 = api.req("PUT", f"/products/{p['id']}", {"description": nd})
                    ok = ok and st2 in (200, 201)
                descs[p["id"]] = True
            feitos += ok
            falhas += not ok
            if not ok:
                print("  ✖", v.get("sku"), st, str(j)[:150])
    ex = next(iter(alvo_u.values()), [(None, None)])[0][0]
    if ex:
        d0 = nome_txt(ex.get("description")); m = PESO.search(d0)
        print("Exemplo:", nome_txt(ex["name"]), "| antes:", m.group(0) if m else "NÃO ACHADO", "| depois:", PESO.search(nome_txt(novo_desc(ex.get("description"), "2 a 5 g"))).group(0) if m else "-")
        sem = [nome_txt(p["name"]) for l in alvo_u.values() for p, _ in l if not PESO.search(nome_txt(p.get("description")))] + [nome_txt(p["name"]) for p, _ in alvo_c if not PESO.search(nome_txt(p.get("description")))]
        print(f"Descrições sem 'Peso aproximado' (só o peso muda): {len(sem)}", sem[:5])
    print(f"{'SIMULAÇÃO: ' if simular else ''}{feitos} variantes ajustadas, {falhas} falhas.")
    sys.exit(1 if falhas else 0)


if __name__ == "__main__":
    main()
