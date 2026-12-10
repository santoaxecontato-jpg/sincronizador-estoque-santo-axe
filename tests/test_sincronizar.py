import json, os, sys, io, contextlib
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import sincronizar as S

S.PAUSA = 0
V = lambda vid, sku, stock, mgmt=True, loc=None, price="10.00": {"id": vid, "sku": sku, "stock": stock, "stock_management": mgmt, "price": price,
                                                   "inventory_levels": ([{"location_id": loc, "stock": stock}] if loc else [])}
# Origem: 260 produtos para forçar paginação (per_page 200)
ORIG = [{"id": i, "variants": [V(10000 + i, f"SKU-{i}", 500)]} for i in range(260)]
ORIG[0]["variants"][0]["stock"] = 0            # esgotado
ORIG[1]["variants"][0]["stock_management"] = False  # infinito
ORIG[2]["variants"][0]["stock"] = 7
ORIG[3]["variants"][0]["price"] = "20.00"
# Destino: mesmos SKUs (minúsculo/espaço) + 1 SKU próprio + 60 variantes para forçar 2 lotes
DEST = [
    {"id": 1, "variants": [V(1, " sku-0 ", 500, loc="LOCA")]},   # vai a 0 (com location)
    {"id": 2, "variants": [V(2, "SKU-1", 0)]},                   # origem infinita, destino 0 -> 100
    {"id": 3, "variants": [V(3, "SKU-2", 500), V(4, "SKU-3", 500)]},  # 500->7 ; igual
    {"id": 4, "variants": [V(5, "PROPRIO-1", 3)]},               # não existe na origem
    {"id": 5, "variants": [V(6, "SKU-4", None, mgmt=False)]},    # destino infinito -> 500
] + [{"id": 100 + i, "variants": [V(1000 + i, f"SKU-{10 + i}", 1)]} for i in range(60)]

calls = []
class FakeApi(S.Api):
    def req(self, method, path, body=None, tentativas=6):
        calls.append((self.nome, method, path, body))
        data = ORIG if self.nome == "ORIGEM" else DEST
        if method == "GET":
            import re; page = int(re.search(r"[?&]page=(\d+)", path).group(1))
            chunk = data[(page - 1) * S.PER_PAGE: page * S.PER_PAGE]
            return (200, chunk) if chunk else (404, {"description": "Last page"})
        if method == "PATCH":
            assert len([v for p in body for v in p["variants"]]) <= 50
            return 200, [{"id": p["id"], "variants": [{"id": v["id"], "success": True} for v in p["variants"]]} for p in body]
S.Api = FakeApi
S.resolver_loja = lambda ref: ref

def run(simular):
    calls.clear()
    os.environ["SEGREDOS"] = json.dumps({"ORIGEM": "111 tokO", "LOJA_LUZ_DO_CAMINHO": "222 tokL", "github_token": "x"})
    os.environ["SIMULAR"] = "true" if simular else "false"
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        try: S.main()
        except SystemExit as e: code = e.code
    return code, buf.getvalue()

code, out = run(True)
assert code == 0, out
assert not [c for c in calls if c[1] == "PATCH"], "simulação não pode gravar"
code, out = run(False)
print(out)
patches = [c for c in calls if c[1] == "PATCH"]
assert len(patches) == 2, len(patches)            # 64 atualizações -> 2 lotes
flat = {v["id"]: v["inventory_levels"][0] for c in patches for p in c[3] for v in p["variants"]}
assert flat[1] == {"stock": 0, "location_id": "LOCA"}
assert flat[2] == {"stock": 100}
assert flat[3] == {"stock": 7}
assert 4 not in flat
assert flat[6] == {"stock": 500}
assert flat[1000] == {"stock": 500}
gets = [c for c in calls if c[0] == "ORIGEM" and c[1] == "GET"]
assert len(gets) == 2                              # paginação da origem
rel = open("relatorio.csv", encoding="utf-8-sig").read()
assert "PROPRIO-1" in rel and "SKU não existe" in rel
print("TODOS OS TESTES PASSARAM")

# ---- modo preço (+10%) na mesma loja
os.environ["SEGREDOS"] = json.dumps({"ORIGEM": "111 tokO", "LOJA_LUZ": "222 tokL preco+10%"})
os.environ["SIMULAR"] = "false"; calls.clear()
with contextlib.redirect_stdout(io.StringIO()):
    try: S.main()
    except SystemExit as e: assert e.code == 0
flat = {v["id"]: v for c in calls if c[1] == "PATCH" for p in c[3] for v in p["variants"]}
assert flat[4] == {"id": 4, "price": 22.0}, flat[4]          # só preço (estoque já igual)
assert flat[3]["price"] == 11.0 and flat[3]["inventory_levels"] == [{"stock": 7}]
assert 5 not in flat
# config inválida
try: S.ler_config({"ORIGEM": "1 t", "LOJA_X": "2 t precox"}); raise AssertionError
except ValueError: pass
assert S.ler_config({"ORIGEM": "1 t", "LOJA_X": "2 t preco-5,5%"})[1][0]["preco"] == -0.055
print("TESTES DE PREÇO PASSARAM")
