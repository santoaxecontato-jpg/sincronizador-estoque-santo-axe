#!/usr/bin/env python3
"""
Sincronizador de estoque Santo Axé -> lojas Nuvemshop dos revendedores.

Lê o estoque de todos os produtos da loja de ORIGEM (Santo Axé), procura nas
lojas vinculadas os produtos com o MESMO SKU e copia o estoque. Item esgotado
na origem fica com estoque 0 (Esgotado) na loja do revendedor.
Opcional por loja: copiar também o PREÇO da Santo Axé (com ou sem margem %).
Nunca mexe em nome, descrição, fotos ou visibilidade.

Configuração (segredos do GitHub, lidos da variável de ambiente SEGREDOS):
  ORIGEM        "<endereço ou ID da loja Santo Axé> <token>"
  LOJA_<NOME>   "<endereço ou ID da loja do revendedor> <token> [preco|preco+20%|preco-5%]"
                (sem a 3ª parte: só estoque; "preco": estoque + preço igual ao da Santo Axé;
                 "preco+20%": estoque + preço da Santo Axé com 20% a mais)

Uso local:  SEGREDOS='{"ORIGEM":"...","LOJA_X":"..."}' python sincronizar.py [--simular]
"""
import json, os, re, sys, time, csv, threading, urllib.request, urllib.error

API = "https://api.nuvemshop.com.br/2025-03/{store}"
UA = "Sincronizador Santo Axe (github.com/santoaxecontato-jpg)"
PER_PAGE = 200
LOTE = 50                      # limite da API por chamada de stock-price
ESTOQUE_SE_INFINITO = int(os.environ.get("ESTOQUE_SE_INFINITO", "100"))
PAUSA = 0.55                   # ~2 req/s (limite da Nuvemshop)


def norm_sku(s):
    return re.sub(r"\s+", "", str(s or "")).upper()


# ---------------------------------------------------------------- HTTP
class Api:
    def __init__(self, store, token, nome):
        self.base, self.token, self.nome = API.format(store=store), token, nome
        self.calls = 0
        self._lock, self._prox = threading.Lock(), 0.0   # limite de ~2 req/s, seguro entre threads
        self.auth = "Authentication"   # cabeçalho clássico; troca para Authorization se recusar

    def req(self, method, path, body=None, tentativas=6):
        url = self.base + path
        data = json.dumps(body).encode() if body is not None else None
        for t in range(tentativas):
            with self._lock:
                agora = time.monotonic()
                espera = self._prox - agora
                self._prox = max(agora, self._prox) + PAUSA
            if espera > 0:
                time.sleep(espera)
            r = urllib.request.Request(url, data=data, method=method, headers={
                self.auth: ("bearer " if self.auth == "Authentication" else "Bearer ") + self.token,
                "User-Agent": UA, "Content-Type": "application/json"})
            self.calls += 1
            try:
                with urllib.request.urlopen(r, timeout=60) as resp:
                    txt = resp.read().decode()
                    return resp.status, (json.loads(txt) if txt else None)
            except urllib.error.HTTPError as e:
                txt = e.read().decode(errors="replace")
                if e.code == 401 and self.auth == "Authentication":
                    self.auth = "Authorization"; continue
                if e.code == 429 or e.code >= 500:
                    espera = 2 + 2 * t
                    try: espera = max(espera, int(e.headers.get("x-rate-limit-reset", "0")) / 1000)
                    except ValueError: pass
                    print(f"  [{self.nome}] HTTP {e.code}, aguardando {espera:.0f}s…", flush=True)
                    time.sleep(espera); continue
                try: j = json.loads(txt)
                except ValueError: j = {"erro": txt[:300]}
                return e.code, j
            except (urllib.error.URLError, TimeoutError) as e:
                print(f"  [{self.nome}] falha de rede ({e}), tentando de novo…", flush=True)
                time.sleep(3 + 3 * t)
        raise RuntimeError(f"[{self.nome}] {method} {path}: sem resposta após {tentativas} tentativas")

    def produtos(self):
        """Todos os produtos (id + variantes), paginando."""
        return listar_produtos(self, "id,variants")


# ---------------------------------------------------------------- leitura única por rodada
# Na rotina automática, montagem, estoque e fotos rodam em sequência no mesmo job. Com CACHE_PRODUTOS
# apontando para uma pasta temporária, cada loja é lida UMA vez por rodada e a leitura é reaproveitada.
CACHE_BASE = {"id", "variants", "images"}


def _cache_arq(api):
    d = os.environ.get("CACHE_PRODUTOS", "")
    return os.path.join(d, re.sub(r"\W+", "_", api.base) + ".json") if d else ""


def invalidar_cache(api):
    arq = _cache_arq(api)
    if arq and os.path.exists(arq):
        os.remove(arq)


def listar_produtos(api, campos="id,variants"):
    pedidos = {c.strip() for c in campos.split(",") if c.strip()}
    arq = _cache_arq(api)
    if arq:
        try:
            with open(arq, encoding="utf-8") as f:
                c = json.load(f)
            if pedidos <= set(c["campos"]):
                return c["prods"]
        except (OSError, ValueError, KeyError):
            pass
        pedidos |= CACHE_BASE
    out, page = [], 1
    while True:
        st, j = api.req("GET", f"/products?per_page={PER_PAGE}&page={page}&fields={','.join(sorted(pedidos))}")
        if st == 404:                      # passou da última página
            break
        if st == 401 or st == 403:
            try:   # marca para a rotina tentar de novo em outra máquina (lista de IPs da Nuvemshop)
                open(os.environ.get("MARCA_RECUSA", "/tmp/acesso_recusado"), "a").write(f"{api.nome} {st}\n")
            except OSError:
                pass
            raise PermissionError(f"[{api.nome}] acesso recusado (HTTP {st}): {str(j)[:300]}")
        if st != 200:
            raise RuntimeError(f"[{api.nome}] erro ao listar produtos (HTTP {st}): {j}")
        out += j
        if len(j) < PER_PAGE:
            break
        page += 1
    if arq:
        os.makedirs(os.path.dirname(arq), exist_ok=True)
        tmp = arq + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"campos": sorted(pedidos), "prods": out}, f)
        os.replace(tmp, arq)
    return out


# ---------------------------------------------------------------- lojas
def resolver_loja(ref):
    """Aceita ID numérico, ou endereço da loja (descobre o ID pelo código do site)."""
    ref = ref.strip()
    if ref.isdigit():
        return ref
    url = ref if ref.startswith("http") else "https://" + ref
    r = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(r, timeout=40) as resp:
        html = resp.read().decode(errors="replace")
    m = re.search(r"LS\.store\s*=\s*\{\s*id\s*:\s*(\d+)", html)
    if m:
        return m.group(1)
    m = re.search(r"/stores/(\d{3})/(\d{3})/(\d{3})/", html)
    if m:
        return str(int("".join(m.groups())))
    raise ValueError(f"não encontrei o ID da loja no site {url}. Use o ID numérico no lugar do endereço.")


def ler_config(segredos):
    if "ORIGEM" not in segredos:
        sys.exit("Falta o segredo ORIGEM (endereço da loja Santo Axé + token).")
    def parse(nome, v):
        partes = v.split()
        if len(partes) not in (2, 3):
            raise ValueError(f"O segredo {nome} deve ter: <endereço ou ID da loja> <token> [preco|preco+N%] (separados por espaço)")
        cfg = {"nome": nome, "ref": partes[0], "token": partes[1], "preco": None}
        if len(partes) == 3:
            m = re.fullmatch(r"pre[cç]o(?:([+-]\d+(?:[.,]\d+)?)%)?", partes[2].strip().lower())
            if not m:
                raise ValueError(f"No segredo {nome}, a 3ª parte deve ser 'preco', 'preco+20%' ou 'preco-5%'")
            cfg["preco"] = float((m.group(1) or "0").replace(",", ".")) / 100
        return cfg
    origem = parse("ORIGEM", segredos["ORIGEM"])
    lojas = [parse(k, v) for k, v in sorted(segredos.items()) if k.startswith("LOJA_")]
    return origem, lojas


# ---------------------------------------------------------------- lógica
def estoque_origem(produtos):
    """SKU -> estoque (None = infinito / sem controle)."""
    m, dup, precos = {}, set(), {}
    for p in produtos:
        for v in p.get("variants", []):
            sku = norm_sku(v.get("sku"))
            if not sku:
                continue
            est = v.get("stock")
            if v.get("stock_management") is False:
                est = None
            try: pr = float(v.get("price")) if v.get("price") not in (None, "") else None
            except (TypeError, ValueError): pr = None
            if pr is not None: precos.setdefault(sku, pr)
            if sku in m:
                dup.add(sku)
                # SKU repetido na origem: soma os estoques (None vence)
                if m[sku] is None or est is None: m[sku] = None
                else: m[sku] += est
            else:
                m[sku] = est
    return m, dup, precos


def planejar(origem, produtos_destino, precos=None, margem=None, historico=(), originais=None):
    """Retorna (atualizacoes, relatorio). Atualizações: lista de dicts por variante.
    historico: SKUs que já existiram na Santo Axé (se sumiram, o estoque vai a 0).
    originais: variant_id -> SKU original (produtos criados pelo robô; vale mesmo se o revendedor mudou o SKU)."""
    upd, nao_achados, iguais, removidos = [], [], 0, 0
    historico, originais = set(historico), (originais or {})
    for p in produtos_destino:
        for v in p.get("variants", []):
            sku = originais.get(str(v.get("id"))) or norm_sku(v.get("sku"))
            if not sku:
                continue
            if sku not in origem:
                if sku in historico or str(v.get("id")) in originais:
                    # produto saiu da Santo Axé: fica Esgotado na loja do revendedor
                    atual = None if v.get("stock_management") is False else v.get("stock")
                    if atual != 0:
                        lv = v.get("inventory_levels") or []
                        upd.append({"produto": p["id"], "variante": v["id"], "sku": sku, "de": atual, "para": 0,
                                    "preco_de": None, "preco": None, "removido": True,
                                    "location_id": (lv[0].get("location_id") if lv else None)})
                        removidos += 1
                    else:
                        iguais += 1
                    continue
                nao_achados.append(sku); continue
            alvo = origem[sku]
            atual = None if v.get("stock_management") is False else v.get("stock")
            if alvo is None:
                # origem sem controle de estoque = sempre disponível
                alvo = None if (atual is None or atual > 0) else ESTOQUE_SE_INFINITO
            if alvo is not None and atual == alvo:
                alvo = None
            novo_preco = preco_ant = None
            if margem is not None and precos and sku in precos:
                novo_preco = round(precos[sku] * (1 + margem), 2)
                try: preco_ant = float(v.get("price"))
                except (TypeError, ValueError): preco_ant = None
                if preco_ant is not None and abs(preco_ant - novo_preco) < 0.005:
                    novo_preco = None
            if alvo is None and novo_preco is None:
                iguais += 1; continue
            lv = v.get("inventory_levels") or []
            upd.append({"produto": p["id"], "variante": v["id"], "sku": sku, "de": atual,
                        "para": (int(alvo) if alvo is not None else None),
                        "preco_de": preco_ant, "preco": novo_preco,
                        "location_id": (lv[0].get("location_id") if lv else None)})
    return upd, {"nao_achados": nao_achados, "iguais": iguais, "removidos": removidos}


def lotes_payload(upd):
    """Agrupa em chamadas de no máximo 50 variantes para PATCH /products/stock-price."""
    for i in range(0, len(upd), LOTE):
        grupo, por_prod = upd[i:i + LOTE], {}
        for u in grupo:
            var = {"id": u["variante"]}
            if u.get("para") is not None:
                lvl = {"stock": u["para"]}
                if u["location_id"]:
                    lvl["location_id"] = u["location_id"]
                var["inventory_levels"] = [lvl]
            if u.get("preco") is not None:
                var["price"] = u["preco"]
            por_prod.setdefault(u["produto"], []).append(var)
        yield grupo, [{"id": pid, "variants": vs} for pid, vs in por_prod.items()]


def aplicar(api, upd):
    ok, falhas = 0, []
    for grupo, body in lotes_payload(upd):
        st, j = api.req("PATCH", "/products/stock-price", body)
        if st == 200:
            sucesso = {v["id"] for p in (j or []) for v in p.get("variants", []) if v.get("success")}
            for u in grupo:
                if u["variante"] in sucesso: ok += 1
                else: falhas.append((u["sku"], "não confirmado pela API"))
        else:
            for u in grupo:
                falhas.append((u["sku"], f"HTTP {st}: {json.dumps(j, ensure_ascii=False)[:200]}"))
    return ok, falhas


# ---------------------------------------------------------------- principal
def main():
    simular = "--simular" in sys.argv or os.environ.get("SIMULAR", "").lower() in ("1", "true", "sim")
    segredos = json.loads(os.environ.get("SEGREDOS") or "{}")
    import lojas as L
    origem_cfg, lojas = L.carregar(segredos)
    lojas = [l for l in lojas if l.get("ativo", True)]
    if not lojas:
        print("Nenhuma loja de revendedor conectada ainda. Nada a fazer.")
    resumo, linhas_csv, erro_geral = [], [], False

    print("Lendo estoque da loja de origem…", flush=True)
    sid = resolver_loja(origem_cfg["ref"])
    api_o = Api(sid, origem_cfg["token"], "ORIGEM")
    prods_o = api_o.produtos()
    origem, dup, precos = estoque_origem(prods_o)
    esgot = sum(1 for e in origem.values() if e == 0)
    print(f"  Origem (loja {sid}): {len(prods_o)} produtos, {len(origem)} SKUs, {esgot} esgotados.", flush=True)

    import registro as RG
    reg = RG.carregar()

    def sync_uma(loja):
        linhas, erro = [], False
        nome = loja.get("titulo") or loja["nome"][5:].replace("_", " ").title()
        print(f"\n== {nome} ==", flush=True)
        try:
            if loja.get("erro_cfg"):
                raise ValueError(loja["erro_cfg"])
            lid = resolver_loja(loja["ref"])
            api = Api(lid, loja["token"], nome)
            prods = api.produtos()
            upd, rel = planejar(origem, prods, precos, loja["preco"], reg["skus_santo_axe"],
                                reg["lojas"].get(str(lid), {}).get("variantes", {}))
            modo = "estoque" if loja["preco"] is None else f"estoque + preço ({loja['preco']*100:+g}%)"
            print(f"  Modo: {modo}", flush=True)
            n_var = sum(len(p.get("variants", [])) for p in prods)
            print(f"  {len(prods)} produtos / {n_var} variantes; {len(upd)} para atualizar; "
                  f"{rel['iguais']} já iguais; {rel['removidos']} saíram da Santo Axé (vão a Esgotado); "
                  f"{len(rel['nao_achados'])} SKUs não existem na Santo Axé (não mexo).", flush=True)
            ok, falhas = (0, []) if simular else aplicar(api, upd)
            fp = lambda x: "" if x is None else f"{x:.2f}".replace(".", ",")
            for u in upd:
                est_de = "" if u["para"] is None else (u["de"] if u["de"] is not None else "infinito")
                linhas.append([nome, u["sku"], est_de, "" if u["para"] is None else u["para"],
                                   fp(u["preco_de"]) if u["preco"] is not None else "", fp(u["preco"]),
                                   "simulado" if simular else "ok"])
            for sku, motivo in falhas:
                linhas.append([nome, sku, "", "", "", "", "FALHA: " + motivo])
            for sku in rel["nao_achados"]:
                linhas.append([nome, sku, "", "", "", "", "SKU não existe na Santo Axé"])
            zerados = sum(1 for u in upd if u["para"] == 0)
            n_preco = sum(1 for u in upd if u["preco"] is not None)
            row = [nome, lid, modo, len(prods), len(upd), zerados, n_preco, ok, len(falhas), len(rel["nao_achados"]), ""]
            if falhas:
                erro = True
                print(f"  ⚠ {len(falhas)} falhas. Ex.: {falhas[:3]}", flush=True)
            if not simular and (ok or falhas):
                L.avisar(segredos, loja, status=f"Estoque sincronizado: {ok} alterações" + (f", {len(falhas)} falhas" if falhas else ""))
        except Exception as e:  # uma loja com problema não para as outras
            erro = True
            print(f"  ✖ {e}", flush=True)
            if not simular:
                L.avisar(segredos, loja, status="Erro na sincronização: " + str(e)[:200])
            row = [nome, loja["ref"], "", "", "", "", "", "", "", "", str(e)[:200]]
        return row, linhas, erro


    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=int(os.environ.get("LOJAS_PARALELO", "4"))) as ex:
        for row, lin, er in ex.map(sync_uma, lojas):
            resumo.append(row); linhas_csv += lin; erro_geral |= er

    # relatórios
    with open("relatorio.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["Loja", "SKU", "Estoque antes", "Estoque novo", "Preço antes", "Preço novo", "Situação"])
        w.writerows(linhas_csv)
    md = [f"## Sincronização de estoque {'(SIMULAÇÃO, nada foi gravado)' if simular else ''}",
          f"Origem: loja {sid}: {len(prods_o)} produtos, {len(origem)} SKUs, **{esgot} esgotados**."
          + (f" Atenção: {len(dup)} SKUs repetidos na origem." if dup else ""), "",
          "| Loja | ID | Modo | Produtos | A atualizar | Viraram esgotado | Preços alterados | Gravados | Falhas | SKUs fora do catálogo | Erro |",
          "|---|---|---|---|---|---|---|---|---|---|---|"]
    md += ["| " + " | ".join(str(c) for c in r) + " |" for r in resumo]
    md += ["", "Detalhes por SKU no arquivo **relatorio.csv** (anexo desta execução)."]
    txt = "\n".join(md)
    print("\n" + txt)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(txt + "\n")
    sys.exit(1 if erro_geral else 0)


if __name__ == "__main__":
    main()
