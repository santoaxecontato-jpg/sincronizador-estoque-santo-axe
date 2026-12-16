import json, os, sys, io, contextlib, re, tempfile, threading, collections
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import sincronizar as S
S.PAUSA = 0
import lojas as L, montar as M, registro as RG
RG.ARQ = os.path.join(tempfile.mkdtemp(), "dados", "registro.json")

N_LOJAS, N_PROD = 28, 120
ORIG = [{"id": i, "name": {"pt": f"P{i} | Santo Axé"}, "categories": [{"id": 1}], "images": [{"src": f"http://o/{i}.jpg", "position": 1}],
         "variants": [{"id": 10 * i, "sku": f"SKU-{i}", "price": "1.00", "stock": 5, "stock_management": True}]} for i in range(N_PROD)]
STORES = {"5477821": {"products": ORIG, "categories": [{"id": 1, "name": {"pt": "Geral"}, "parent": None}]}}
for k in range(N_LOJAS):
    STORES[str(1000 + k)] = {"products": [], "categories": []}
lock, seq, full_gets = threading.Lock(), [10 ** 6], []

class FakeApi(S.Api):
    def __init__(self, store, token, nome):
        super().__init__(store, token, nome); self.store = store
    def req(self, method, path, body=None, tentativas=6):
        db = STORES[self.store]
        if method == "GET":
            rec = path.split("?")[0].strip("/")
            if self.store == "5477821" and rec == "products" and "fields=" not in path:
                full_gets.append(path)
            page = int(re.search(r"[?&]page=(\d+)", path).group(1))
            with lock:
                ch = list(db[rec][(page - 1) * S.PER_PAGE: page * S.PER_PAGE])
            return (200, ch) if ch else (404, {})
        with lock:
            seq[0] += 1; nid = seq[0]
            if path == "/categories":
                db["categories"].append({"id": nid, "name": body["name"], "parent": body["parent"]}); return 201, {"id": nid}
            if path == "/products":
                assert "santo ax" not in json.dumps(body, ensure_ascii=False).lower()
                vs = [dict(v, id=nid * 10 + n) for n, v in enumerate(body["variants"])]
                db["products"].append({"id": nid, "variants": vs}); return 201, {"id": nid, "variants": vs}
        return 200, {}
S.Api = FakeApi; S.resolver_loja = lambda r: r
lista = [{"id": "5477821", "nome": "SA", "origem": True, "token": "t"}] + \
        [{"id": str(1000 + k), "nome": f"Loja {k}", "token": "t", "montada": "NÃO", "ativo": True} for k in range(N_LOJAS)]
L._get_json = lambda url, data=None: lista if data is None else {"ok": 1}
import json as J
_load = J.load
J.load = lambda f, **k: {} if getattr(f, "name", "").endswith("fotos.json") else _load(f, **k)
os.environ.update(SEGREDOS=json.dumps({"CONECTOR_URL": "u", "CONECTOR_CHAVE": "K"}), LOJA="PENDENTES", SIMULAR="false")
os.chdir(tempfile.mkdtemp())
with contextlib.redirect_stdout(io.StringIO()):
    try: M.main()
    except SystemExit as e: assert e.code in (0, None)
for k in range(N_LOJAS):
    skus = collections.Counter(v["sku"] for p in STORES[str(1000 + k)]["products"] for v in p["variants"])
    assert len(skus) == N_PROD and max(skus.values()) == 1, (k, len(skus), skus.most_common(1))
reg = RG.carregar()
assert len(reg["lojas"]) == N_LOJAS and all(len(v["variantes"]) == N_PROD for v in reg["lojas"].values())
assert len(full_gets) == 1, "catálogo completo deve ser lido uma única vez"
# 2ª rodada (rotina de 3 em 3h): nada novo -> não lê catálogo completo e não cria nada
full_gets.clear(); antes = sum(len(s["products"]) for s in STORES.values())
for l in lista[1:]: l["montada"] = "SIM"
os.environ["LOJA"] = "TODAS"
with contextlib.redirect_stdout(io.StringIO()):
    try: M.main()
    except SystemExit as e: assert e.code in (0, None)
assert not full_gets and sum(len(s["products"]) for s in STORES.values()) == antes
print(f"TESTE {N_LOJAS} LOJAS EM PARALELO PASSOU: {N_LOJAS * N_PROD} produtos, sem duplicar nem faltar")
