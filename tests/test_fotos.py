import json, os, sys, io, contextlib, re
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import sincronizar as S
S.PAUSA = 0
import fotos as F
ORIG = [{"id": 1, "variants": [{"sku": "A-1"}], "images": [{"src": "http://o/a2.jpg", "position": 2}, {"src": "http://o/a1.jpg", "position": 1}]},
        {"id": 2, "variants": [{"sku": "B-1"}, {"sku": "B-2"}], "images": [{"src": "http://o/b.jpg", "position": 1}]},
        {"id": 3, "variants": [{"sku": "SEMFOTO"}], "images": []}]
DEST = [{"id": 10, "variants": [{"sku": " a-1 "}], "images": []},          # 2 fotos da origem, ordem 1,2
        {"id": 11, "variants": [{"sku": "B-2"}], "images": []},            # variante
        {"id": 12, "variants": [{"sku": "A-1"}], "images": [{"src": "x"}]}, # já tem
        {"id": 13, "variants": [{"sku": "GH-9"}], "images": []},           # fallback GitHub
        {"id": 14, "variants": [{"sku": "NADA"}], "images": []}]           # sem foto
calls = []
class FakeApi(S.Api):
    def req(self, method, path, body=None, tentativas=6):
        calls.append((self.nome, method, path, body))
        data = ORIG if self.nome == "ORIGEM" else DEST
        if method == "GET":
            page = int(re.search(r"[?&]page=(\d+)", path).group(1))
            ch = data[(page-1)*S.PER_PAGE: page*S.PER_PAGE]
            return (200, ch) if ch else (404, {})
        return 201, {"id": 1}
S.Api = FakeApi; S.resolver_loja = lambda r: r
orig_load = json.load
json.load = lambda f, **k: {"GH-9": "http://gh/9.jpg"} if getattr(f, "name", "").endswith("fotos.json") else orig_load(f, **k)
os.environ.update(SEGREDOS=json.dumps({"ORIGEM": "1 t", "LOJA_LUZ": "2 t", "LOJA_OUTRA": "3 t"}), LOJA="luz", SIMULAR="false")
os.chdir("/tmp")
with contextlib.redirect_stdout(io.StringIO()) as out:
    try: F.main()
    except SystemExit as e: assert e.code == 0, out.getvalue()
posts = [(c[0], c[2], c[3]) for c in calls if c[1] == "POST"]
assert all(p[0] == "Luz" for p in posts)            # só a loja escolhida
assert posts == [("Luz", "/products/10/images", {"src": "http://o/a1.jpg", "position": 1}),
                 ("Luz", "/products/10/images", {"src": "http://o/a2.jpg", "position": 2}),
                 ("Luz", "/products/11/images", {"src": "http://o/b.jpg", "position": 1}),
                 ("Luz", "/products/13/images", {"src": "http://gh/9.jpg", "position": 1})], posts
rel = open("/tmp/relatorio_fotos.csv", encoding="utf-8-sig").read()
assert "NADA" in rel and "GitHub" in rel
print("TESTES DE FOTOS PASSARAM")
