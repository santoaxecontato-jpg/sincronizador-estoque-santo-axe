"""A rotina automática lê cada loja uma vez só por rodada; a montagem invalida a leitura quando cria produtos."""
import os, sys, tempfile, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["CACHE_PRODUTOS"] = tempfile.mkdtemp()
import sincronizar as S

class Falsa:
    def __init__(self, base): self.base, self.nome, self.gets, self.campos = base, "teste", 0, []
    def req(self, m, path, body=None):
        self.gets += 1
        self.campos.append(path.split("fields=")[1])
        pg = int(path.split("&page=")[1].split("&")[0])
        if pg > 2: return 404, []
        n = S.PER_PAGE if pg == 1 else 5
        return 200, [{"id": pg * 1000 + i, "variants": [{"sku": f"A{pg}-{i}"}], "images": [], "description": "x"} for i in range(n)]

api = Falsa("https://x/1")
a = S.listar_produtos(api, "id,variants,description")   # montagem (origem)
g = api.gets
b = S.listar_produtos(api, "id,variants")               # estoque
c = S.listar_produtos(api, "id,variants,images")        # fotos
assert api.gets == g == 2, api.gets                     # 2 páginas, lidas uma vez só
assert len(a) == len(b) == len(c) == S.PER_PAGE + 5
assert "images" in api.campos[0] and "description" in api.campos[0]

d = Falsa("https://x/2")
S.listar_produtos(d, "id,variants"); S.listar_produtos(d, "id,variants,images")
assert d.gets == 2 and "description" not in d.campos[0]  # loja de revendedor: sem descrição (mais leve)
S.invalidar_cache(d)
S.listar_produtos(d, "id,variants")
assert d.gets == 4                                      # depois de criar produtos, lê de novo

del os.environ["CACHE_PRODUTOS"]
e = Falsa("https://x/3"); S.listar_produtos(e, "id,variants"); S.listar_produtos(e, "id,variants")
assert e.gets == 4                                      # sem a pasta (execuções manuais): sempre lê na hora
print("ok: leitura única por rodada")
