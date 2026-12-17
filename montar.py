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
import json, os, re, sys, csv, copy, threading, hashlib
from concurrent.futures import ThreadPoolExecutor, as_completed
import sincronizar as S
import lojas as L
import registro as RG

CAMPOS_PRODUTO = ["name", "description", "handle", "attributes", "published", "free_shipping", "requires_shipping",
                  "seo_title", "seo_description", "brand", "tags", "video_url"]
CAMPOS_VARIANTE = ["price", "promotional_price", "stock_management", "stock", "weight", "width", "height", "depth",
                   "sku", "barcode", "mpn", "age_group", "gender", "values"]


def listar(api, recurso, campos=None):
    if recurso == "products" and campos:
        return S.listar_produtos(api, campos)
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


PARALELO = int(os.environ.get("PARALELO", "6"))

# ---------------------------------------------------------------- sem marca Santo Axé na loja do revendedor
_MARCA = r"santo\s*ax[ée](?:\s+(?:oficial|distribuidora))?"
_RE_SEP = re.compile(r"\s*[|\-–—:]\s*" + _MARCA + r"\s*$", re.I)
_RE_PREP = re.compile(r"\b(n[ao]|d[ao]|pel[ao]|com a|com o|à|a)\s+" + _MARCA + r"\b", re.I)
_RE_URL = re.compile(r"(https?://)?(www\.)?santoaxeoficial\.com\.br[^\s\"'<]*", re.I)
_RE_MARCA = re.compile(_MARCA, re.I)
_PREP = {"na": "na", "no": "na", "da": "da", "do": "da", "pela": "pela", "pelo": "pela", "com a": "com a", "com o": "com a", "à": "à", "a": "a"}


def limpar_texto(t):
    """Tira o nome/site Santo Axé de um texto (título, descrição, SEO, tags)."""
    if not isinstance(t, str) or not t:
        return t
    s = _RE_URL.sub("", t)
    s = _RE_SEP.sub("", s)
    s = _RE_PREP.sub(lambda m: _PREP.get(m.group(1).lower(), m.group(1)) + " nossa loja", s)
    s = _RE_MARCA.sub("nossa loja", s)
    return re.sub(r"[ \t]{2,}", " ", s).strip()


def limpar_tags(t):
    if not isinstance(t, str):
        return t
    return ",".join(x.strip() for x in t.split(",") if x.strip() and not _RE_MARCA.search(x) and not _RE_URL.search(x))


def limpar_campo(v, campo=None):
    if campo == "tags":
        return limpar_tags(v)
    if isinstance(v, dict):
        return {k: limpar_texto(x) for k, x in v.items()}
    return limpar_texto(v)


CAMPOS_TEXTO = ["name", "description", "seo_title", "seo_description", "tags"]


def desc_limpa(p):
    d = p.get("description")
    return limpar_campo(d) if d not in (None, "", {}) else None


def hash_desc(d):
    return hashlib.md5(json.dumps(d, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:12]


def corpo_produto(p, mapa_cat, fotos_gh):
    b = {k: copy.deepcopy(p[k]) for k in CAMPOS_PRODUTO if p.get(k) not in (None, "", [], {})}
    for k in CAMPOS_TEXTO:
        if k in b:
            b[k] = limpar_campo(b[k], k)
    if b.get("brand") and _RE_MARCA.search(str(b["brand"])):
        b.pop("brand")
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


LOJAS_PARALELO = int(os.environ.get("LOJAS_PARALELO", "4"))
REG_LOCK = threading.RLock()


def preparar_loja(loja, prods_o_leve, reg, simular):
    """Fase leve: lê a loja, adota produtos da Santo Axé já existentes, limpa textos (1x) e diz o que falta."""
    sid = S.resolver_loja(loja["ref"])
    api = S.Api(sid, loja["token"], loja["titulo"])
    prods_d = listar(api, "products", "id,variants")
    tem = {S.norm_sku(v.get("sku")) for p in prods_d for v in p.get("variants", []) if v.get("sku")}
    with REG_LOCK:
        orig_mem = dict(reg["lojas"].get(str(sid), {}).get("variantes", {}))
    destino = {}  # SKU Santo Axé -> id do produto na loja do revendedor (vale mesmo se o SKU foi alterado)
    for p in prods_d:
        for v in p.get("variants", []):
            s_ = orig_mem.get(str(v.get("id"))) or S.norm_sku(v.get("sku"))
            if s_:
                destino.setdefault(s_, p["id"])
    with REG_LOCK:
        # proteção contra duplicação: o que o robô já criou nesta loja nunca é criado de novo
        tem |= RG.skus_criados(reg, sid)
        # adota na memória os produtos da Santo Axé que já estão na loja (criados antes, importados por planilha…)
        hist = set(reg["skus_santo_axe"])
        info = RG.loja(reg, sid)
        mem = info["variantes"]
        for p in prods_d:
            for v in p.get("variants", []):
                s_ = S.norm_sku(v.get("sku"))
                if s_ in hist and str(v.get("id")) not in mem:
                    mem[str(v["id"])] = s_
        textos_ok = info.get("textos_ok")
    if not simular and not textos_ok:
        corrigir_textos(api, sid, reg)
        with REG_LOCK:
            RG.loja(reg, sid)["textos_ok"] = True
    faltam = [p["id"] for p in prods_o_leve
              if not any(S.norm_sku(v.get("sku")) in tem for v in p.get("variants") or [])
              and any(v.get("sku") for v in p.get("variants") or [])]
    print(f"  [{loja['titulo']}] tem {len(prods_d)} produtos; faltam {len(faltam)} da Santo Axé.", flush=True)
    return {"api": api, "sid": sid, "faltam": faltam, "destino": destino}


def montar_loja(loja, prep, prods_o, cats_o, fotos_gh, simular, segredos, reg):
    api, sid = prep["api"], prep["sid"]
    ids = set(prep["faltam"])
    faltam = [p for p in prods_o if p["id"] in ids]
    if not faltam:
        return {"criados": 0, "falhas": [], "cats": 0, "linhas": [], "faltavam": 0}
    if not simular:
        L.avisar(segredos, loja, status=f"Montando: {len(faltam)} produtos…")
    mapa, n_cat = copiar_categorias(api, cats_o, listar(api, "categories"), simular)
    criados, falhas, linhas = 0, [], []
    if simular:
        for p in faltam:
            corpo, fonte = corpo_produto(p, mapa, fotos_gh)
            sku = next((v.get("sku") for v in p.get("variants") or [] if v.get("sku")), "")
            linhas.append([loja["titulo"], sku, len(corpo.get("images", [])), fonte or "sem foto", "simulado"])
        return {"criados": 0, "falhas": [], "cats": n_cat, "linhas": linhas, "faltavam": len(faltam)}

    def um(p):
        corpo, fonte = corpo_produto(p, mapa, fotos_gh)
        try:
            ok, j, erro = criar(api, corpo)
        except Exception as e:  # um produto com problema não derruba os outros
            ok, j, erro = False, None, str(e)[:200]
        return p, corpo, fonte, ok, j, erro

    feitos = 0
    with ThreadPoolExecutor(max_workers=PARALELO) as ex:
        futs = [ex.submit(um, p) for p in faltam]
        for fut in as_completed(futs):
            p, corpo, fonte, ok, j, erro = fut.result()
            feitos += 1
            sku = next((v.get("sku") for v in p.get("variants") or [] if v.get("sku")), "")
            with REG_LOCK:
                _registrar(reg, sid, loja, corpo, fonte, ok, j, erro, sku, linhas, falhas)
                if ok:
                    if corpo.get("description") is not None:
                        RG.loja(reg, sid).setdefault("desc", {})[str(p["id"])] = hash_desc(corpo["description"])
                    criados += 1
                    if criados % 50 == 0:
                        RG.salvar(reg)
            if feitos % 200 == 0:
                print(f"  [{loja['titulo']}] … {feitos}/{len(faltam)}", flush=True)
                L.avisar(segredos, loja, status=f"Montando: {feitos}/{len(faltam)} produtos…")
    if criados:
        S.invalidar_cache(api)   # a loja mudou: a próxima etapa lê de novo
    return {"criados": criados, "falhas": falhas, "cats": n_cat, "linhas": linhas, "faltavam": len(faltam)}


def atualizar_descricoes(loja, prep, prods_o_leve, reg, simular, segredos):
    """Produtos vinculados: a descrição acompanha a da Santo Axé (sem o nome Santo Axé).
    Só envia quando a descrição da Santo Axé mudou desde a última vez que foi aplicada nesta loja."""
    api, sid, destino = prep["api"], prep["sid"], prep["destino"]
    with REG_LOCK:
        aplicadas = dict(RG.loja(reg, sid).get("desc", {}))
    fila = []
    for p in prods_o_leve:
        d = desc_limpa(p)
        if d is None:
            continue
        h = hash_desc(d)
        if aplicadas.get(str(p["id"])) == h:
            continue
        pid_dest = next((destino[S.norm_sku(v.get("sku"))] for v in p.get("variants") or []
                         if S.norm_sku(v.get("sku")) in destino), None)
        if pid_dest:
            fila.append((p["id"], pid_dest, d, h))
    if not fila:
        return 0, 0
    print(f"  [{loja['titulo']}] descrições para atualizar: {len(fila)}", flush=True)
    if simular:
        return len(fila), 0
    if len(fila) > 200:
        L.avisar(segredos, loja, status=f"Atualizando descrições: {len(fila)} produtos…")

    def um(item):
        po, pd, d, h = item
        try:
            st, _ = api.req("PUT", f"/products/{pd}", {"description": d})
        except Exception:
            st = 0
        return po, h, st in (200, 201)

    ok = falhas = 0
    with ThreadPoolExecutor(max_workers=PARALELO) as ex:
        for po, h, sucesso in ex.map(um, fila):
            with REG_LOCK:
                if sucesso:
                    RG.loja(reg, sid).setdefault("desc", {})[str(po)] = h
                    ok += 1
                    if ok % 200 == 0:
                        RG.salvar(reg)
                else:
                    falhas += 1
    print(f"  [{loja['titulo']}] descrições atualizadas: {ok}" + (f", falhas: {falhas}" if falhas else ""), flush=True)
    return ok, falhas


def _registrar(reg, sid, loja, corpo, fonte, ok, j, erro, sku, linhas, falhas):
    if ok:
        vs_ids = [v.get("id") for v in (j or {}).get("variants") or []]
        mem = RG.loja(reg, sid)["variantes"]
        for vo, vid in zip(corpo["variants"], vs_ids):
            if vid and vo.get("sku"):
                mem[str(vid)] = S.norm_sku(vo["sku"])
        if not vs_ids:  # resposta sem variantes: guarda ao menos o SKU para não duplicar
            for vo in corpo["variants"]:
                if vo.get("sku"):
                    mem["p%s-%s" % ((j or {}).get("id"), S.norm_sku(vo["sku"]))] = S.norm_sku(vo["sku"])
        linhas.append([loja["titulo"], sku, len(corpo.get("images", [])), fonte or "sem foto", "criado"])
    else:
        falhas.append((sku, erro))
        linhas.append([loja["titulo"], sku, 0, "", "FALHA " + erro])


def corrigir_textos(api, sid, reg):
    """Remove 'Santo Axé' de nome/descrição/SEO/tags/marca dos produtos da Santo Axé já existentes na loja."""
    with REG_LOCK:
        hist = set(reg["skus_santo_axe"])
        mem = dict(RG.loja(reg, sid)["variantes"])
    prods = listar(api, "products", "id,variants,name,description,seo_title,seo_description,tags,brand")
    n = 0
    for p in prods:
        nossos = any(str(v.get("id")) in mem or S.norm_sku(v.get("sku")) in hist for v in p.get("variants", []))
        if not nossos:
            continue
        mud = {}
        for k in CAMPOS_TEXTO:
            if p.get(k) not in (None, "", {}, []):
                novo = limpar_campo(p[k], k)
                if novo != p[k]:
                    mud[k] = novo
        if p.get("brand") and _RE_MARCA.search(str(p["brand"])):
            mud["brand"] = ""
        if mud:
            st, j = api.req("PUT", f"/products/{p['id']}", mud)
            n += st in (200, 201)
    if n:
        print(f"  Textos corrigidos (sem 'Santo Axé'): {n} produtos.", flush=True)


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
    print("Lendo SKUs da Santo Axé…", flush=True)
    api_o = S.Api(S.resolver_loja(origem["ref"]), origem["token"], "ORIGEM")
    prods_o_leve = listar(api_o, "products", "id,variants,description")
    reg = RG.carregar()
    reg["skus_santo_axe"] += [S.norm_sku(v.get("sku")) for p in prods_o_leve for v in p.get("variants") or [] if v.get("sku")]
    print(f"  {len(prods_o_leve)} produtos na Santo Axé. Verificando {len(lojas)} loja(s)…", flush=True)

    resumo, linhas, erro = [], [], False
    preps = {}
    def fase_a(loja):
        try:
            return loja, preparar_loja(loja, prods_o_leve, reg, simular), None
        except Exception as e:
            return loja, None, e
    with ThreadPoolExecutor(max_workers=LOJAS_PARALELO) as ex:
        for loja, prep, e in ex.map(fase_a, lojas):
            if e:
                erro = True
                print(f"  ✖ [{loja['titulo']}] {e}", flush=True)
                resumo.append([loja["titulo"], "", "", "", "", "", str(e)[:200]])
                if not simular:
                    L.avisar(segredos, loja, status="Erro: " + str(e)[:200])
            else:
                preps[loja["ref"]] = prep

    prods_o, cats_o = [], []
    if any(p["faltam"] for p in preps.values()):
        print("Lendo produtos completos e categorias da Santo Axé…", flush=True)
        prods_o = listar(api_o, "products")
        cats_o = listar(api_o, "categories")
        print(f"  {len(prods_o)} produtos, {len(cats_o)} categorias.", flush=True)

    def fase_b(loja):
        try:
            r = montar_loja(loja, preps[loja["ref"]], prods_o, cats_o, fotos_gh, simular, segredos, reg)
            r["desc_ok"], r["desc_falhas"] = atualizar_descricoes(loja, preps[loja["ref"]], prods_o_leve, reg, simular, segredos)
            return loja, r, None
        except Exception as e:
            return loja, None, e
    with ThreadPoolExecutor(max_workers=LOJAS_PARALELO) as ex:
        for loja, r, e in ex.map(fase_b, [l for l in lojas if l["ref"] in preps]):
            if e:
                erro = True
                print(f"  ✖ [{loja['titulo']}] {e}", flush=True)
                resumo.append([loja["titulo"], "", "", "", "", "", str(e)[:200]])
                if not simular:
                    L.avisar(segredos, loja, status="Erro: " + str(e)[:200])
                continue
            linhas += r["linhas"]
            resumo.append([loja["titulo"], r["faltavam"], r["cats"], r["criados"], len(r["falhas"]), r.get("desc_ok", 0), ""])
            erro |= bool(r["falhas"]) or bool(r.get("desc_falhas"))
            if not simular:
                with REG_LOCK:
                    RG.salvar(reg)
                if r["faltavam"] or str(loja.get("montada")).upper() != "SIM":
                    st = (f"Montada: {r['criados']} produtos criados" if r["faltavam"] else "Completa") + \
                         (f", {len(r['falhas'])} falhas (ver relatório no GitHub)" if r["falhas"] else "")
                    L.avisar(segredos, loja, montada="SIM", status=st)

    if not simular:
        with REG_LOCK:
            RG.salvar(reg)
    with open("relatorio_montagem.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["Loja", "SKU", "Fotos", "Origem da foto", "Situação"])
        w.writerows(linhas)
    md = [f"## Montagem de lojas {'(SIMULAÇÃO, nada foi gravado)' if simular else ''}",
          f"Santo Axé: {len(prods_o_leve)} produtos.", "",
          "| Loja | Produtos que faltavam | Categorias criadas | Produtos criados | Falhas | Descrições atualizadas | Erro |",
          "|---|---|---|---|---|---|---|"]
    md += ["| " + " | ".join(str(c) for c in r) + " |" for r in resumo]
    md += ["", "Detalhes no arquivo **relatorio_montagem.csv** (anexo desta execução)."]
    txt = "\n".join(md)
    print("\n" + txt)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8").write(txt + "\n")
    sys.exit(1 if erro else 0)


if __name__ == "__main__":
    main()
