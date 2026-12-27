import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import atualizar_precos as A
import sincronizar as S


def V(i, sku, pr): return {"id": i, "sku": sku, "price": pr}


def test_travas():
    prods = [{"id": 1, "variants": [V(10, "A-1", "60.54"), V(11, " b-2", "10.00")]},
             {"id": 2, "variants": [V(20, "C-3", "7.00"), V(21, "D-4", None), V(22, "OUTRO", "1.00")]},
             {"id": 3, "variants": [V(30, "E-5", "9.00")]}]
    upd, ja, div, fora = A.planejar(prods, {"A-1": [60.54, 69.19], "B-2": [9, 10], "C-3": [6, 8],
                                            "D-4": [1, 2], "E-5": [9, 8], "Z-9": [1, 2]})
    assert [(u["variante"], u["preco"]) for u in upd] == [(10, 69.19)]
    assert ja == ["B-2"] and fora == ["Z-9"] and {d[0] for d in div} == {"C-3", "D-4", "E-5"}


def test_so_preco_no_envio():
    upd = [{"sku": str(i), "produto": i, "variante": i, "location_id": None, "para": None, "preco": 2.0} for i in range(120)]
    lotes = [b for _, b in S.lotes_payload(upd)]
    assert len(lotes) == 3
    assert all(set(v) == {"id", "price"} for b in lotes for p in b for v in p["variants"])
