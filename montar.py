#!/usr/bin/env python3
"""
Monta (e completa) a loja Nuvemshop de revendedores a partir da loja Santo Axé.

- Recria as categorias da Santo Axé (mesma árvore).
- Cria todos os produtos que a loja do revendedor ainda não tem (comparando pelo SKU),
  com nome, descrição, categorias, variações, preço, peso, medidas, SKU, código de barras,
  tags, SEO, marca, estoque e FOTOS (as mesmas da Santo Axé; se não houver, a do GitHub).
- Não mexe em produtos que já existem na loja do revendedor (estoque/preço ficam com o sincronizador).
- Não copia o preço de custo da Santo Axé.

Uso: LOJA=<id da loja | PENDENTES | TODAS> SIMULAR=true|false python montar.py
  PENDENTES (padrão) = lojas conectadas que ainda não foram montadas.
  TODAS = todas as lojas ativas (cria só os produtos novos; usado na rotina diária).
"""
import json, os, sys, csv, copy
import sincronizar as S
import lojas as L
import registro as RG

CAMPOS_PRODUTO = ["name", "description", "handle", "attributes", "published", "free_shipping", "requires_shipping",
                  "seo_title", "seo_description", "brand", "tags", "video_url"]
CAMPOS_VARIANTE = ["price", "promotional_price", "stock_management", "stock", "weight", "width", "height", "depth",
                   "sku", "barcode", "mpn", "age_group", "gender", "values"]


def listar(api, recurso, campos=None):
    out, page = [], 1
    while True:
        q = f"/{recurso}?per_page={S.PER_PAGE}&page={page}" + (f"&fields={campos}" if campos else "")
        st, j = api.req("GET", q)
        if st == 404:
            break
        if st in (401, 403):
            raise PermissionError(f"[{api.nome}] acesso recusado (HTTP {st}). O app foi desinstalado ou está sem permissão de Produtos.")
        if st != 200:
            raise RuntimeError(f"[{api.nome}] erro ao listar {recurso} (HTTP {st}): {j}")
        out += j
        if len(j) < S.PER_PAGE:
            break
        page += 1
    return out


def nome_cat(c):
    n = c.get("name") or {}
    return (n.get("pt") or n.get("es") or next(iter(n.values()), "") if isinstance(n, dict) else str(n)).strip()


def caminhos(cats):
    """id -> caminho 'Pai > Filho' (em minúsculas para comparar)."""
    by = {c["id"]: c for c in cats}
    memo = {}
    def path(i, d=0):
        if i in memo: return memo[i]
        c = by.get(i)
        if not c or d > 20: return ""
        p = nome_cat(c).lower()
        if c.get("parent") and c["parent"] in by:
            p = path(c["parent"], d + 1) + " > " + p
        memo[i] = p
        return p
    return {i: path(i) for i in by}


def copiar_categorias(api, cats_o, cats_d, simular):
    """Garante a mesma árvore de categorias. Retorna id_origem -> id_destino."""
    po, pd = caminhos(cats_o), caminhos(cats_d)
    existe = {v: k for k, v in pd.items()}
    by = {c["id"]: c for c in cats_o}
    mapa, criadas = {}, 0
    for cid in sorted(by, key=lambda i: po[i].count(" > ")):  # pais antes dos filhos
        if po[cid] in existe:
            mapa[cid] = existe[po[cid]]; continue
        c = by[cid]
        corpo = {"name": c.get("name"), "parent": mapa.get(c.get("parent"))}
        for k in ("description", "handle", "seo_title", "seo_description"):
            if c.get(k): corpo[k] = c[k]
        if simular:
            mapa[cid] = -cid; criadas += 1; continue
        st, j = api.req("POST", "/categories", corpo)
        if st not in (200, 201):
            corpo.pop("handle", None)
            st, j = api.req("POST", "/categories", corpo)
        if st in (200, 201):
            mapa[cid] = j["id"]; existe[po[cid]] = j["id"]; criadas += 1
        else:
            print(f"  ⚠ categoria '{po[cid]}' não criada (HTTP {st}): {str(j)[:150]}", flush=True)
    return mapa, criadas


def corpo_produto(p, mapa_cat, fotos_gh):
    b = {k: copy.deepcopy(p[k]) for k in CAMPOS_PRODUTO if p.get(k) not in (None, "", [], {})}
    b["categories"] = [mapa_cat[c["id"]] for c in p.get("categories") or [] if mapa_cat.get(c["id"], -1) > 0]
    vs = []
    for v in p.get("variants") or []:
        nv = {k: copy.deepcopy(v[k]) for k in CAMPOS_VARIANTE if v.get(k) not in (None, "")}
        if v.get("stock_management") is False:
            nv.pop("stock", None)
        vs.append(nv)
    b["variants"] = vs
    imgs = sorted(p.get("images") or [], key=lambda i: i.get("position") or 0)
    fotos = [{"src": i["src"], "position": n} for n, i in enumerate(imgs, 1) if i.get("src")]
    fonte = "loja Santo Axé" if fotos else ""
    if not fotos:
        for v in vs:
            u = fotos_gh.get(S.norm_sku(v.get("sku")))
            if u:
                fotos, fonte = [{"src": u, "position": 1}], "GitHub"; break
    if fotos:
        b["images"] = fotos[:10]
    return b, fonte


def criar(api, corpo):
    """Cria o produto; se a Nuvemshop recusar, tenta de novo sem o que costuma dar conflito."""
    st, j = api.req("POST", "/products", corpo)
    if st in (200, 201):
        return True, j, ""
    erro = f"HTTP {st}: {json.dumps(j, ensure_ascii=False)[:200]}"
    c2 = dict(corpo); c2.pop("handle", None)
    imgs = c2.pop("images", None)
    st, j = api.req("POST", "/products", c2)
    if st not in (200, 201):
        return False, None, erro
    for im in imgs or []:  # fotos uma a uma (se alguma falhar, o produto fica com as outras)
        api.req("POST", f"/products/{j['id']}/images", im)
    return True, j, ""


def montar_loja(loja, prods_o, cats_o, fotos_gh, simular, segredos, reg):
    sid = S.resolver_loja(loja["ref"])
    api = S.Api(sid, loja["token"], loja["titulo"])
    prods_d = listar(api, "products", "id,variants")
    tem = {S.norm_sku(v.get("sku")) for p in prods_d for v in p.get("variants", []) if v.get("sku")}
    # proteção contra duplicação: o que o robô já criou nesta loja nunca é criado de novo
    tem |= RG.skus_criados(reg, sid)
    faltam = [p for p in prods_o
              if not any(S.norm_sku(v.get("sku")) in tem for v in p.get("variants") or [])
              and any(v.get("sku") for v in p.get("variants") or [])]
    print(f"  Loja tem {len(prods_d)} produtos; faltam {len(faltam)} da Santo Axé.", flush=True)
    if not faltam:
        return {"criados": 0, "falhas": [], "cats": 0, "linhas": [], "faltavam": 0}
    if not simular:
        L.avisar(segredos, loja, status=f"Montando: {len(faltam)} produtos…")
    mapa, n_cat = copiar_categorias(api, cats_o, listar(api, "categories"), simular)
    criados, falhas, linhas = 0, [], []
    for k, p in enumerate(faltam, 1):
        corpo, fonte = corpo_produto(p, mapa, fotos_gh)
        sku = next((v.get("sku") for v in p.get("variants") or [] if v.get("sku")), "")
        if simular:
            linhas.append([loja["titulo"], sku, len(corpo.get("images", [])), fonte or "sem foto", "simulado"]); continue
        ok, j, erro = criar(api, corpo)
        if ok:
            criados += 1
            vs_ids = [v.get("id") for v in (j or {}).get("variants") or []]
            mem = RG.loja(reg, sid)["variantes"]
            for vo, vid in zip(corpo["variants"], vs_ids):
                if vid and vo.get("sku"):
                    mem[str(vid)] = S.norm_sku(vo["sku"])
            if not vs_ids:  # resposta sem variantes: guarda ao menos o SKU para não duplicar
                for vo in corpo["variants"]:
                    if vo.get("sku"): mem["p%s-%s" % ((j or {}).get("id"), S.norm_sku(vo["sku"]))] = S.norm_sku(vo["sku"])
            if criados % 50 == 0:
                RG.salvar(reg)
            linhas.append([loja["titulo"], sku, len(corpo.get("images", [])), fonte or "sem foto", "criado"])
        else:
            falhas.append((sku, erro)); linhas.append([loja["titulo"], sku, 0, "", "FALHA " + erro])
        if k % 200 == 0:
            print(f"  … {k}/{len(faltam)}", flush=True)
            L.avisar(segredos, loja, status=f"Montando: {k}/{len(faltam)} produtos…")
    return {"criados": criados, "falhas": falhas, "cats": n_cat, "linhas": linhas, "faltavam": len(faltam)}


def main():
    simular = "--simular" in sys.argv or os.environ.get("SIMULAR", "").lower() in ("1", "true", "sim")
    alvo = (os.environ.get("LOJA") or "PENDENTES").strip()
    segredos = json.loads(os.environ.get("SEGREDOS") or "{}")
    origem, lojas = L.carregar(segredos)
    lojas = [l for l in lojas if l.get("ativo", True)]
    if alvo.upper() == "PENDENTES":
        lojas = [l for l in lojas if l.get("fonte") == "conector" and str(l.get("montada")).upper() not in ("SIM",)]
    elif alvo.upper() != "TODAS":
        a = alvo.upper().replace(" ", "_")
        lojas = [l for l in lojas if l["ref"] == alvo or l["nome"] == a or l["nome"] == "LOJA_" + a]
        if not lojas:
            sys.exit(f"Loja '{alvo}' não encontrada entre as lojas conectadas.")
    if not lojas:
        print("Nenhuma loja para montar."); return

    here = os.path.dirname(os.path.abspath(__file__))
    fotos_gh = json.load(open(os.path.join(here, "fotos.json"), encoding="utf-8"))
    print("Lendo produtos e categorias da Santo Axé…", flush=True)
    api_o = S.Api(S.resolver_loja(origem["ref"]), origem["token"], "ORIGEM")
    prods_o = listar(api_o, "products")
    cats_o = listar(api_o, "categories")
    print(f"  {len(prods_o)} produtos, {len(cats_o)} categorias.", flush=True)
    reg = RG.carregar()
    reg["skus_santo_axe"] += [S.norm_sku(v.get("sku")) for p in prods_o for v in p.get("variants") or [] if v.get("sku")]

    resumo, linhas, erro = [], [], False
    for loja in lojas:
        print(f"\n== {loja['titulo']} ==", flush=True)
        try:
            r = montar_loja(loja, prods_o, cats_o, fotos_gh, simular, segredos, reg)
            if not simular:
                RG.salvar(reg)
            linhas += r["linhas"]
            resumo.append([loja["titulo"], r["faltavam"], r["cats"], r["criados"], len(r["falhas"]), ""])
            if r["falhas"]:
                erro = True
            if not simular:
                st = (f"Montada: {r['criados']} produtos criados" if r["faltavam"] else "Completa") + \
                     (f", {len(r['falhas'])} falhas (ver relatório no GitHub)" if r["falhas"] else "")
                L.avisar(segredos, loja, montada="SIM", status=st)
        except Exception as e:
            erro = True
            print(f"  ✖ {e}", flush=True)
            resumo.append([loja["titulo"], "", "", "", "", str(e)[:200]])
            if not simular:
                L.avisar(segredos, loja, status="Erro: " + str(e)[:200])

    if not simular:
        RG.salvar(reg)
    with open("relatorio_montagem.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["Loja", "SKU", "Fotos", "Origem da foto", "Situação"])
        w.writerows(linhas)
    md = [f"## Montagem de lojas {'(SIMULAÇÃO, nada foi gravado)' if simular else ''}",
          f"Santo Axé: {len(prods_o)} produtos, {len(cats_o)} categorias.", "",
          "| Loja | Produtos que faltavam | Categorias criadas | Produtos criados | Falhas | Erro |",
          "|---|---|---|---|---|---|"]
    md += ["| " + " | ".join(str(c) for c in r) + " |" for r in resumo]
    md += ["", "Detalhes no arquivo **relatorio_montagem.csv** (anexo desta execução)."]
    txt = "\n".join(md)
    print("\n" + txt)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8").write(txt + "\n")
    sys.exit(1 if erro else 0)


if __name__ == "__main__":
    main()
