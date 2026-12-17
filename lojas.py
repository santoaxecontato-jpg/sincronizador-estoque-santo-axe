"""Lista de lojas: vem do Conector (Apps Script) e, por compatibilidade, dos segredos ORIGEM / LOJA_*."""
import json, os, re, urllib.request, urllib.parse
import sincronizar as S


def _get_json(url, data=None):
    req = urllib.request.Request(url, data=data, headers={"User-Agent": S.UA, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode())


def parse_preco(txt):
    txt = (txt or "").strip().lower()
    if not txt:
        return None
    m = re.fullmatch(r"pre[cç]o(?:\s*([+-]\s*\d+(?:[.,]\d+)?)\s*%)?", txt)
    if not m:
        raise ValueError(f"opção de preço inválida: {txt!r} (use vazio, 'preco' ou 'preco+30%')")
    return float((m.group(1) or "0").replace(" ", "").replace(",", ".")) / 100


def carregar(segredos):
    """Retorna (origem, lojas). Cada loja: dict nome, ref, token, preco, ativo, montada, fonte."""
    origem, lojas = None, []
    url, chave = segredos.get("CONECTOR_URL", "").strip(), segredos.get("CONECTOR_CHAVE", "").strip()
    if url and chave:
        dados = _get_json(url + ("&" if "?" in url else "?") + urllib.parse.urlencode({"acao": "lojas", "chave": chave}))
        if isinstance(dados, dict) and dados.get("erro"):
            raise RuntimeError("Conector recusou: " + dados["erro"])
        for d in dados:
            if os.environ.get("GITHUB_ACTIONS") and d.get("token"):
                print(f"::add-mask::{d['token']}", flush=True)
            cfg = {"nome": "LOJA_" + re.sub(r"\W+", "_", (d.get("nome") or d["id"])).strip("_").upper(),
                   "titulo": d.get("nome") or d["id"], "ref": str(d["id"]), "token": d["token"],
                   "ativo": d.get("ativo", True), "montada": d.get("montada", ""), "fonte": "conector"}
            try:
                cfg["preco"] = parse_preco(d.get("preco"))
            except ValueError as e:
                cfg["preco"], cfg["erro_cfg"] = None, str(e)
            if d.get("origem"):
                origem = cfg
            else:
                lojas.append(cfg)
    if "ORIGEM" in segredos and origem is None:
        o, _ = S.ler_config({"ORIGEM": segredos["ORIGEM"]})
        origem = dict(o, titulo="Santo Axé", fonte="segredo")
    for k, v in sorted(segredos.items()):
        if k.startswith("LOJA_"):
            _, [c] = S.ler_config({"ORIGEM": "x x", k: v})
            lojas.append(dict(c, titulo=k[5:].replace("_", " ").title(), ativo=True, montada="", fonte="segredo"))
    if origem is None and not (url and chave) and "ORIGEM" not in segredos:
        print("Ainda não configurado: falta o segredo CONECTOR_URL/CONECTOR_CHAVE (ou ORIGEM). Nada a fazer.")
        raise SystemExit(0)
    if origem is None:
        raise SystemExit("A loja Santo Axé (origem) não está conectada: instale o app na loja Santo Axé ou crie o segredo ORIGEM.")
    return origem, lojas


def avisar(segredos, loja, **campos):
    """Envia status da loja ao Conector (ignora se a loja não veio de lá)."""
    url, chave = segredos.get("CONECTOR_URL", "").strip(), segredos.get("CONECTOR_CHAVE", "").strip()
    if loja.get("fonte") != "conector" or not url or not chave:
        return
    corpo = dict(campos, acao="status", chave=chave, id=loja["ref"])
    try:
        _get_json(url, json.dumps(corpo).encode())
    except Exception as e:  # status é só informativo
        print(f"  (não consegui atualizar a planilha de revendedores: {e})", flush=True)
