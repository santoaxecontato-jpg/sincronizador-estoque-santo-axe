import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import corrigir_ean as C
assert C.gtin_ok("7894222619996") and not C.gtin_ok("7,89E+12") and not C.gtin_ok("") and not C.gtin_ok("7894222619995")
mapa = {"A-1": "7894222619996", "B-2": "7894222620008"}
prods = [{"id": 1, "variants": [{"id": 10, "sku": "A-1", "barcode": "7,89E+12"},
                                {"id": 11, "sku": "B-2", "barcode": "7894222590363"},   # válido: não mexe
                                {"id": 12, "sku": "C-3", "barcode": ""}]},              # sem EAN no Bling
         {"id": 2, "variants": [{"id": 20, "sku": "MEU-SKU", "barcode": None}]}]
p = C.planejar(prods, mapa, lambda vid: "B-2" if vid == 20 else None)   # revendedor trocou o SKU
assert p == [(1, 10, "A-1", "7,89E+12", "7894222619996"), (2, 20, "B-2", "", "7894222620008")], p
print("ok ean")
