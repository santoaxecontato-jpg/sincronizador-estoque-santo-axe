import json, os, sys, io, contextlib, re
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import sincronizar as S
S.PAUSA = 0
import lojas as L
import montar as M
import registro as RG, tempfile
RG.ARQ = os.path.join(tempfile.mkdtemp(), 'dados', 'registro.json')

# ---------- dados da origem
CATS_O = [{"id": 1, "name": {"pt": "Imagens"}, "parent": None},
          {"id": 2, "name": {"pt": "Gesso"}, "parent": 1},
          {"id": 3, "name": {"pt": "Velas"}, "parent": None}]
def prod(pid, sku, imgs=(), cats=(2,), seo_title=None, **kw):
    v = {"id": pid * 10, "sku": sku, "price": "10.00", "stock": 500, "stock_management": True, "weight": "0.3",
         "width": "4", "height": "9", "depth": "1", "barcode": "", "cost": "3.00", "values": []}
    v.update(kw)
    return {"id": pid, "name": {"pt": f"Produto {sku}"}, "description": {"pt": "<p>desc</p>"}, "handle": {"pt": f"p-{pid}"},
            "attributes": [], "published": True, "tags": "a,santo axe,b", "brand": "Santo Axé",
            "seo_title": {"pt": f"Produto {sku} | Santo Axé"}, "seo_description": {"pt": "Compre na Santo Axé com desconto no Pix."}, "categories": [{"id": c} for c in cats],
            "images": [{"src": s, "position": n} for n, s in enumerate(imgs, 1)], "variants": [v]}
PRODS_O = [prod(1, "A-1", ["http://o/a1.jpg", "http://o/a2.jpg"], seo_title=None),
           prod(2, "B-1"),                         # sem foto na loja -> GitHub
           prod(3, "C-1", cats=(3,)),              # sem foto em lugar nenhum
           prod(4, "JA-EXISTE"),                   # revendedor já tem
           prod(5, "INF", stock_management=False, stock=None),
           prod(6, "FALHA-HANDLE")]

STORES = {"5477821": {"products": PRODS_O, "categories": CATS_O},
          "999": {"products": [{"id": 77, "variants": [{"id": 7701, "sku": "ja-existe", "stock": 500}]}],
                  "categories": [{"id": 500, "name": {"pt": "Imagens"}, "parent": None}]}}
calls, next_id = [], [1000]

class FakeApi(S.Api):
    def __init__(self, store, token, nome):
        super().__init__(store, token, nome); self.store = store
    def req(self, method, path, body=None, tentativas=6):
        calls.append((self.store, method, path, body))
        db = STORES[self.store]
        if method == "GET":
            rec = path.split("?")[0].strip("/")
            page = int(re.search(r"[?&]page=(\d+)", path).group(1))
            ch = db[rec][(page - 1) * S.PER_PAGE: page * S.PER_PAGE]
            return (200, ch) if ch else (404, {})
        if method == "POST" and path == "/categories":
            next_id[0] += 1
            db["categories"].append({"id": next_id[0], "name": body["name"], "parent": body["parent"]})
            return 201, {"id": next_id[0]}
        if method == "POST" and path == "/products":
            sku = body["variants"][0]["sku"]
            if sku == "FALHA-HANDLE" and "handle" in body:
                return 422, {"handle": ["already taken"]}
            next_id[0] += 1
            pid = next_id[0]
            vs = [dict(v, id=pid * 100 + i) for i, v in enumerate(body["variants"])]
            db["products"].append({"id": pid, "variants": vs})
            return 201, {"id": pid, "variants": vs}
        if method == "POST" and path.endswith("/images"):
            return 201, {"id": 1}
        if method == "PUT" and path.startswith("/products/"):
            return 200, {"id": int(path.rsplit("/", 1)[1])}
        raise AssertionError(path)
S.Api = FakeApi
S.resolver_loja = lambda r: r

status = []
def fake_get_json(url, data=None):
    if data is None:
        assert "acao=lojas" in url and "chave=K" in url
        return [{"id": "5477821", "nome": "Santo Axé", "origem": True, "token": "T0", "ativo": True},
                {"id": "999", "nome": "Luz do Caminho", "origem": False, "token": "T1", "ativo": True, "montada": "NÃO", "preco": ""},
                {"id": "888", "nome": "Inativa", "origem": False, "token": "T2", "ativo": False, "montada": "NÃO"}]
    status.append(json.loads(data)); return {"ok": True}
L._get_json = fake_get_json
M.L._get_json = fake_get_json

json_load = json.load
json.load = lambda f, **k: {"B-1": "http://gh/b.jpg"} if getattr(f, "name", "").endswith("fotos.json") else json_load(f, **k)
os.environ.update(SEGREDOS=json.dumps({"CONECTOR_URL": "https://script/exec", "CONECTOR_CHAVE": "K"}), LOJA="PENDENTES", SIMULAR="false")
os.chdir("/tmp")
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    try: M.main()
    except SystemExit as e: assert e.code in (0, None), buf.getvalue()

posts = [c for c in calls if c[0] == "999" and c[1] == "POST"]
cat_posts = [c[3] for c in posts if c[2] == "/categories"]
# "Imagens" já existia -> cria só Gesso (filho de 500) e Velas
assert cat_posts == [{"name": {"pt": "Velas"}, "parent": None}, {"name": {"pt": "Gesso"}, "parent": 500}] or \
       cat_posts == [{"name": {"pt": "Gesso"}, "parent": 500}, {"name": {"pt": "Velas"}, "parent": None}], cat_posts
prod_posts = [c[3] for c in posts if c[2] == "/products"]
skus = [b["variants"][0]["sku"] for b in prod_posts]
assert "JA-EXISTE" not in skus
assert skus.count("FALHA-HANDLE") == 2 and "handle" not in prod_posts[-1]       # 2ª tentativa sem handle
a1 = next(b for b in prod_posts if b["variants"][0]["sku"] == "A-1")
assert a1["images"] == [{"src": "http://o/a1.jpg", "position": 1}, {"src": "http://o/a2.jpg", "position": 2}]
assert "cost" not in a1["variants"][0], "não pode copiar custo"
txt = json.dumps(prod_posts, ensure_ascii=False).lower()
assert "santo ax" not in txt, "nome Santo Axé vazou para a loja do revendedor"
assert a1["seo_title"] == {"pt": "Produto A-1"} and a1["tags"] == "a,b" and "brand" not in a1
assert a1["seo_description"] == {"pt": "Compre na nossa loja com desconto no Pix."}
gesso_id = [c for c in STORES["999"]["categories"] if c["name"] == {"pt": "Gesso"}][0]["id"]
assert a1["categories"] == [gesso_id]
b1 = next(b for b in prod_posts if b["variants"][0]["sku"] == "B-1")
assert b1["images"] == [{"src": "http://gh/b.jpg", "position": 1}]
c1 = next(b for b in prod_posts if b["variants"][0]["sku"] == "C-1")
assert "images" not in c1
inf = next(b for b in prod_posts if b["variants"][0]["sku"] == "INF")
assert "stock" not in inf["variants"][0] and inf["variants"][0]["stock_management"] is False
assert not [c for c in calls if c[0] == "888"], "loja inativa não pode ser tocada"
assert status[-1]["montada"] == "SIM" and status[-1]["id"] == "999", status[-1]
assert all(s["chave"] == "K" for s in status)

# descrição: produto vinculado antigo (JA-EXISTE, id 77) recebe a descrição da Santo Axé; criados não são reenviados
desc_puts = [c for c in calls if c[1] == "PUT" and c[3] and set(c[3]) == {"description"}]
assert [c[2] for c in desc_puts] == ["/products/77"], [c[2] for c in desc_puts]
assert desc_puts[0][3] == {"description": {"pt": "<p>desc</p>"}}

# 2ª execução (TODAS): nada mais a criar
calls.clear(); os.environ["LOJA"] = "TODAS"
with contextlib.redirect_stdout(io.StringIO()):
    try: M.main()
    except SystemExit as e: assert e.code in (0, None)
assert not [c for c in calls if c[1] == "POST" and c[2] == "/products"], "não pode duplicar produtos"
assert not [c for c in calls if c[1] == "PUT"], "descrição igual não deve ser reenviada"
# Santo Axé muda a descrição de A-1 -> só A-1 é atualizado
PRODS_O[0]["description"] = {"pt": "<p>Nova descrição. Compre na Santo Axé.</p>"}
calls.clear()
with contextlib.redirect_stdout(io.StringIO()):
    try: M.main()
    except SystemExit as e: assert e.code in (0, None)
puts = [(c[2], c[3]) for c in calls if c[1] == "PUT"]
assert len(puts) == 1 and puts[0][1] == {"description": {"pt": "<p>Nova descrição. Compre na nossa loja.</p>"}}, puts

# sincronizar usa as lojas do conector (com preço)
L._get_json = lambda url, data=None: [{"id": "5477821", "nome": "SA", "origem": True, "token": "T0"},
                                      {"id": "999", "nome": "Luz", "token": "T1", "preco": "preco+10%"}] if data is None else {"ok": 1}
o, ls = L.carregar({"CONECTOR_URL": "u", "CONECTOR_CHAVE": "K", "LOJA_VELHA": "123 tok"})
assert o["ref"] == "5477821" and [l["ref"] for l in ls] == ["999", "123"] and abs(ls[0]["preco"] - 0.10) < 1e-9
# não configurado -> sai sem erro
try: L.carregar({}); raise AssertionError
except SystemExit as e: assert e.code == 0

# ---- memória: produtos criados ficam registrados
reg = RG.carregar()
mem = reg["lojas"]["999"]["variantes"]
assert "A-1" in mem.values() and mem.get("7701") == "JA-EXISTE", mem   # criado + adotado
assert "A-1" in reg["skus_santo_axe"] and "FALHA-HANDLE" in reg["skus_santo_axe"]

# ---- proteção contra duplicação: revendedor muda o SKU de A-1 e apaga B-1
L._get_json = fake_get_json
dest = STORES["999"]["products"]
for p in dest:
    for v in p["variants"]:
        if v.get("sku") == "A-1": v["sku"] = "MEU-SKU-NOVO"
STORES["999"]["products"] = [p for p in dest if p["variants"][0].get("sku") != "B-1"]
calls.clear(); os.environ["LOJA"] = "TODAS"
with contextlib.redirect_stdout(io.StringIO()):
    try: M.main()
    except SystemExit as e: assert e.code in (0, None)
assert not [c for c in calls if c[1] == "POST" and c[2] == "/products"], "duplicou produto após mudança de SKU/exclusão"

# ---- sincronizar: SKU original vale; produto que saiu da Santo Axé vai a 0; SKU do revendedor intocado
hist = reg["skus_santo_axe"]
originais = reg["lojas"]["999"]["variantes"]
origem = {"A-1": 7, "C-1": 500, "INF": None}          # B-1, FALHA-HANDLE etc. saíram da Santo Axé
dest = STORES["999"]["products"] + [{"id": 1, "variants": [{"id": 1, "sku": "PROPRIO-DO-REVENDEDOR", "stock": 3}]}]
upd, rel = S.planejar(origem, dest, historico=hist, originais=originais)
by = {u["sku"]: u for u in upd}
assert by["A-1"]["para"] == 7, "SKU alterado pelo revendedor deve seguir o original"
assert by["FALHA-HANDLE"]["para"] == 0 and by["FALHA-HANDLE"].get("removido")
assert "PROPRIO-DO-REVENDEDOR" not in by and "PROPRIO-DO-REVENDEDOR" in rel["nao_achados"]
assert "JA-EXISTE" in by and by["JA-EXISTE"]["para"] == 0     # existia na Santo Axé e saiu
print("TESTES DE MONTAGEM PASSARAM")
