#!/usr/bin/env python3
"""
Copia as FOTOS dos produtos da Santo Axé para a loja Nuvemshop de um revendedor, pelo SKU.

Para cada produto da loja do revendedor que ainda NÃO tem nenhuma foto:
  1. procura o mesmo SKU na loja Santo Axé (ORIGEM) e copia todas as fotos, na mesma ordem;
  2. se lá não houver foto, usa a foto do mapa fotos.json (repositório de fotos no GitHub).
Produtos que já têm foto não são tocados, então pode rodar quantas vezes quiser:
cada execução continua de onde a anterior parou.

Uso: SEGREDOS='{...}' LOJA=LOJA_NOME python fotos.py [--simular]
     LOJA vazio ou "TODAS" = todas as lojas LOJA_* cadastradas.
"""
import json, os, re, sys, csv
import sincronizar as S

MAX_FOTOS = int(os.environ.get("MAX_FOTOS", "10"))


def fotos_origem(produtos):
    """SKU -> lista de URLs das fotos do produto na loja de origem (ordem da loja)."""
    m = {}
    for p in produtos:
        imgs = sorted(p.get("images") or [], key=lambda i: i.get("position") or 0)
        urls = [i["src"] for i in imgs if i.get("src")]
        if not urls:
            continue
        for v in p.get("variants", []):
            sku = S.norm_sku(v.get("sku"))
            if sku and sku not in m:
                m[sku] = urls
    return m


def planejar_fotos(prods_destino, origem, mapa):
    plano, sem_foto, ja_tem = [], [], 0
    for p in prods_destino:
        if p.get("images"):
            ja_tem += 1
            continue
        skus = [S.norm_sku(v.get("sku")) for v in p.get("variants", []) if v.get("sku")]
        urls, fonte = None, None
        for sku in skus:
            if sku in origem:
                urls, fonte = origem[sku], "loja Santo Axé"; break
        if not urls:
            for sku in skus:
                if sku in mapa:
                    urls, fonte = [mapa[sku]], "GitHub"; break
        if urls:
            plano.append({"produto": p["id"], "sku": skus[0] if skus else "", "urls": urls[:MAX_FOTOS], "fonte": fonte})
        else:
            sem_foto.append(skus[0] if skus else str(p["id"]))
    return plano, sem_foto, ja_tem


def listar(api, campos):
    return S.listar_produtos(api, campos)


def main():
    simular = "--simular" in sys.argv or os.environ.get("SIMULAR", "").lower() in ("1", "true", "sim")
    # Na rotina automática a verificação de fotos roda no máximo 1x a cada FOTOS_INTERVALO_H horas.
    import registro as RG, time
    intervalo = float(os.environ.get("FOTOS_INTERVALO_H") or 0)
    reg = RG.carregar() if intervalo else None
    if intervalo and not simular and time.time() - reg.get("fotos_em", 0) < intervalo * 3600:
        print(f"Verificação de fotos já feita nas últimas {intervalo:g} h. Nada a fazer agora.")
        return
    segredos = json.loads(os.environ.get("SEGREDOS") or "{}")
    import lojas as L
    origem_cfg, lojas = L.carregar(segredos)
    alvo = (os.environ.get("LOJA") or "").strip().upper()
    if alvo and alvo != "TODAS":
        if not alvo.startswith("LOJA_"):
            alvo = "LOJA_" + alvo
        lojas = [l for l in lojas if l["nome"] == alvo or l["ref"] == alvo.replace("LOJA_", "")]
        if not lojas:
            sys.exit(f"Não existe o segredo {alvo}. Confira o nome em Settings > Secrets.")
    here = os.path.dirname(os.path.abspath(__file__))
    mapa = json.load(open(os.path.join(here, "fotos.json"), encoding="utf-8"))

    print("Lendo fotos da loja Santo Axé…", flush=True)
    sid = S.resolver_loja(origem_cfg["ref"])
    api_o = S.Api(sid, origem_cfg["token"], "ORIGEM")
    origem = fotos_origem(listar(api_o, "id,variants,images"))
    print(f"  {len(origem)} SKUs com foto na loja Santo Axé; {len(mapa)} no mapa do GitHub.", flush=True)

    resumo, linhas, erro = [], [], False
    for loja in lojas:
        nome = loja.get("titulo") or loja["nome"][5:].replace("_", " ").title()
        print(f"\n== {nome} ==", flush=True)
        try:
            api = S.Api(S.resolver_loja(loja["ref"]), loja["token"], nome)
            prods = listar(api, "id,variants,images")
            plano, sem_foto, ja_tem = planejar_fotos(prods, origem, mapa)
            n_fotos = sum(len(x["urls"]) for x in plano)
            print(f"  {len(prods)} produtos: {ja_tem} já têm foto, {len(plano)} vão receber {n_fotos} fotos, "
                  f"{len(sem_foto)} sem foto disponível.", flush=True)
            ok_p = ok_f = 0
            for k, x in enumerate(plano, 1):
                if simular:
                    linhas.append([nome, x["sku"], len(x["urls"]), x["fonte"], "simulado"]); continue
                enviados, falha = 0, ""
                for pos, url in enumerate(x["urls"], 1):
                    st, j = api.req("POST", f"/products/{x['produto']}/images", {"src": url, "position": pos})
                    if st in (200, 201):
                        enviados += 1
                    else:
                        falha = f"HTTP {st}: {json.dumps(j, ensure_ascii=False)[:160]}"
                ok_f += enviados
                ok_p += 1 if enviados else 0
                linhas.append([nome, x["sku"], enviados, x["fonte"], "ok" if not falha else "FALHA " + falha])
                if k % 100 == 0:
                    print(f"  … {k}/{len(plano)} produtos", flush=True)
            for sku in sem_foto:
                linhas.append([nome, sku, 0, "", "sem foto na Santo Axé nem no GitHub"])
            falhas = sum(1 for l in linhas if l[0] == nome and str(l[4]).startswith("FALHA"))
            erro |= falhas > 0
            resumo.append([nome, len(prods), ja_tem, len(plano), ok_p, ok_f, falhas, len(sem_foto), ""])
        except Exception as e:
            erro = True
            print(f"  ✖ {e}", flush=True)
            resumo.append([nome, "", "", "", "", "", "", "", str(e)[:200]])

    with open("relatorio_fotos.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["Loja", "SKU", "Fotos enviadas", "Origem da foto", "Situação"])
        w.writerows(linhas)
    md = [f"## Cópia de fotos {'(SIMULAÇÃO, nada foi gravado)' if simular else ''}",
          f"Santo Axé: {len(origem)} SKUs com foto na loja + {len(mapa)} no GitHub.", "",
          "| Loja | Produtos | Já tinham foto | A receber foto | Produtos com foto nova | Fotos enviadas | Falhas | Sem foto disponível | Erro |",
          "|---|---|---|---|---|---|---|---|---|"]
    md += ["| " + " | ".join(str(c) for c in r) + " |" for r in resumo]
    md += ["", "Detalhes no arquivo **relatorio_fotos.csv** (anexo desta execução)."]
    txt = "\n".join(md)
    print("\n" + txt)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8").write(txt + "\n")
    if intervalo and not simular and not erro:
        reg = RG.carregar()
        reg["fotos_em"] = time.time()
        RG.salvar(reg)
    sys.exit(1 if erro else 0)


if __name__ == "__main__":
    main()
