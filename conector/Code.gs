/**
 * Conector Santo Axé Revenda (Google Apps Script)
 *
 * 1) Recebe a autorização da Nuvemshop quando um revendedor instala o app
 *    (troca o "code" pela chave de acesso da loja, que vale até o app ser desinstalado).
 * 2) Guarda as lojas numa planilha "Revendedores" (dados visíveis) e as chaves em
 *    Propriedades do script (ocultas).
 * 3) Entrega a lista de lojas ao robô do GitHub (protegida pela CHAVE_ROBO) e recebe
 *    dele o status de cada loja.
 * 4) Relógio: aciona o robô do GitHub (montagem de hora em hora, se houver loja nova; sincronização a cada 3 h).
 *
 * Propriedades do script (Configurações do projeto › Propriedades do script):
 *   CLIENT_ID      ID do app no portal de parceiros Nuvemshop
 *   CLIENT_SECRET  Client secret do app
 *   CHAVE_ROBO     senha longa combinada com o segredo CONECTOR_CHAVE do GitHub
 *   ORIGEM_ID      5477821 (loja Santo Axé)
 *   GITHUB_TOKEN   token do GitHub (fine-grained) com permissão "Actions: Read and write" só neste repositório
 *   GITHUB_REPO    (opcional) santoaxecontato-jpg/sincronizador-estoque-santo-axe
 */

var COLS = ['ID da loja', 'Loja', 'Endereço', 'E-mail', 'Conectada em', 'Ativo', 'Preço', 'Montada', 'Último status', 'Atualizado em'];
var UA = 'Santo Axe Revenda (github.com/santoaxecontato-jpg)';

function props() { return PropertiesService.getScriptProperties(); }

function planilha() {
  var p = props(), id = p.getProperty('PLANILHA_ID'), ss;
  if (id) { try { ss = SpreadsheetApp.openById(id); } catch (e) { ss = null; } }
  if (!ss) {
    ss = SpreadsheetApp.getActiveSpreadsheet() || SpreadsheetApp.create('Revendedores Santo Axé');
    p.setProperty('PLANILHA_ID', ss.getId());
  }
  var sh = ss.getSheetByName('Revendedores');
  if (!sh) {
    sh = ss.insertSheet('Revendedores');
    sh.getRange(1, 1, 1, COLS.length).setValues([COLS]).setFontWeight('bold').setBackground('#00968a').setFontColor('#ffffff');
    sh.setFrozenRows(1);
    sh.getRange('F2:F').setDataValidation(SpreadsheetApp.newDataValidation().requireValueInList(['SIM', 'NÃO']).build());
    sh.getRange('G:G').setNote('Vazio = só estoque. "preco" = preço igual ao da Santo Axé. "preco+30%" = com 30% a mais.');
  }
  return sh;
}

function linhaDaLoja(sh, storeId) {
  var ids = sh.getRange(2, 1, Math.max(sh.getLastRow() - 1, 1), 1).getValues();
  for (var i = 0; i < ids.length; i++) if (String(ids[i][0]) === String(storeId)) return i + 2;
  return 0;
}

/** Texto vindo de fora: não vira HTML na página nem fórmula na planilha. */
function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return '&#' + c.charCodeAt(0) + ';'; }); }
function texto(s) { s = String(s == null ? '' : s); return /^[=+\-@\t\r]/.test(s) ? "'" + s : s; }

/** Confere a senha do robô sem dar pista pelo tempo de resposta. */
function chaveOk(c) {
  var certa = props().getProperty('CHAVE_ROBO');
  if (!certa || typeof c !== 'string') return false;
  var a = Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256, c), b = Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256, certa), r = 0;
  for (var i = 0; i < b.length; i++) r |= a[i] ^ b[i];
  return r === 0;
}

function agora() { return Utilities.formatDate(new Date(), 'America/Sao_Paulo', 'dd/MM/yyyy HH:mm'); }

function pagina(titulo, texto, ok) {
  var cor = ok ? '#00968a' : '#c2571a';
  var html = '<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">' +
    '<title>' + titulo + '</title><body style="font-family:system-ui,sans-serif;background:#f9f8f0;margin:0;padding:40px 16px;color:#10302d">' +
    '<div style="max-width:520px;margin:auto;background:#fff;border-radius:16px;padding:28px;border-top:8px solid ' + cor + ';box-shadow:0 4px 18px #0001">' +
    '<h1 style="margin:0 0 12px;font-size:24px">' + titulo + '</h1><p style="font-size:16px;line-height:1.5">' + texto + '</p>' +
    '<p style="color:#5b716e;font-size:13px;margin-top:24px">Santo Axé Distribuidora · Revenda</p></div></body>';
  return HtmlService.createHtmlOutput(html).setTitle(titulo).addMetaTag('viewport', 'width=device-width, initial-scale=1');
}

function json(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
}

/* ------------------------------------------------------------------ GET */
function doGet(e) {
  var q = (e && e.parameter) || {};
  if (q.code) return instalar(q.code);
  if (q.acao === 'lojas') {
    if (!chaveOk(q.chave)) return json({ erro: 'chave inválida' });
    return json(listarLojas());
  }
  return pagina('Santo Axé Revenda', 'Para conectar sua loja, use o link de instalação enviado pela Santo Axé.', true);
}

function instalar(code) {
  var p = props();
  try {
    var r = UrlFetchApp.fetch('https://www.nuvemshop.com.br/apps/authorize/token', {
      method: 'post', contentType: 'application/json', muteHttpExceptions: true,
      payload: JSON.stringify({ client_id: p.getProperty('CLIENT_ID'), client_secret: p.getProperty('CLIENT_SECRET'),
                                grant_type: 'authorization_code', code: code })
    });
    var t = JSON.parse(r.getContentText() || '{}');
    if (!t.access_token || !t.user_id) {
      return pagina('Não foi possível conectar', 'A Nuvemshop não confirmou a autorização (' + esc(t.error_description || t.error || r.getResponseCode()) +
        '). Tente instalar de novo pelo link. Se continuar, fale com a Santo Axé.', false);
    }
    var id = String(t.user_id);
    p.setProperty('tok_' + id, t.access_token);

    var nome = '', url = '', email = '';
    try {
      var s = JSON.parse(UrlFetchApp.fetch('https://api.nuvemshop.com.br/2025-03/' + id + '/store', {
        headers: { 'Authentication': 'bearer ' + t.access_token, 'User-Agent': UA }, muteHttpExceptions: true }).getContentText());
      nome = (s.name && (s.name.pt || s.name.es)) || '';
      url = s.url_with_protocol || s.original_domain || '';
      email = s.email || '';
    } catch (err) {}

    var sh = planilha(), row = linhaDaLoja(sh, id), origem = id === String(p.getProperty('ORIGEM_ID'));
    if (!row) {
      sh.appendRow([id, texto(nome), texto(url), texto(email), agora(), 'SIM', '', origem ? 'ORIGEM' : 'NÃO', origem ? 'Loja de origem (Santo Axé)' : 'Aguardando montagem', agora()]);
    } else {
      sh.getRange(row, 2, 1, 3).setValues([[texto(nome), texto(url), texto(email)]]);
      sh.getRange(row, 6).setValue('SIM');
      sh.getRange(row, 9, 1, 2).setValues([[origem ? 'Loja de origem (Santo Axé)' : 'Reconectada', agora()]]);
    }
    if (!origem) acionarGithub('montar.yml', { loja: id, simular: 'false' });

    if (origem) return pagina('Loja Santo Axé conectada ✔', 'A loja de origem está conectada. Os revendedores já podem instalar o app.', true);
    return pagina('Loja conectada ✔', 'Pronto, <b>' + esc(nome || 'sua loja') + '</b> está conectada à Santo Axé.<br><br>' +
      'Os produtos, com fotos, descrições e estoque, vão aparecer na sua loja automaticamente, em geral em menos de 1 hora. ' +
      'Depois disso, o estoque é atualizado a cada 3 horas.<br><br>Você já pode fechar esta página.', true);
  } catch (err) {
    return pagina('Não foi possível conectar', 'Erro: ' + esc(err) + '. Tente de novo pelo link de instalação.', false);
  }
}

function listarLojas() {
  var p = props(), sh = planilha(), n = sh.getLastRow() - 1, out = [];
  if (n < 1) return out;
  var vals = sh.getRange(2, 1, n, COLS.length).getValues();
  vals.forEach(function (v) {
    var id = String(v[0]); if (!id) return;
    var tok = p.getProperty('tok_' + id); if (!tok) return;
    out.push({ id: id, nome: v[1], url: v[2], ativo: String(v[5]).toUpperCase() !== 'NÃO',
               preco: String(v[6] || '').trim(), montada: String(v[7]).toUpperCase(),
               origem: id === String(p.getProperty('ORIGEM_ID')), token: tok });
  });
  return out;
}

/* ------------------------------------------------------------------ POST */
function doPost(e) {
  var body = {};
  try { body = JSON.parse(e.postData.contents || '{}'); } catch (err) {}
  // Status vindo do robô do GitHub
  if (body.acao === 'status') {
    if (!chaveOk(body.chave)) return json({ erro: 'chave inválida' });
    var sh = planilha(), row = linhaDaLoja(sh, body.id);
    if (!row) return json({ erro: 'loja não encontrada' });
    if (body.montada) sh.getRange(row, 8).setValue(body.montada);
    if (body.ativo) sh.getRange(row, 6).setValue(body.ativo);
    sh.getRange(row, 9, 1, 2).setValues([[texto(String(body.status || '').slice(0, 300)), agora()]]);
    return json({ ok: true });
  }
  // Webhooks da Nuvemshop (LGPD). O Apps Script não recebe a assinatura do aviso, então o aviso
  // sozinho não vale: só apaga a chave da loja se a própria Nuvemshop confirmar que ela morreu.
  if (body.store_id && /^(store\/redact|app\/uninstalled)$/.test(String(body.event || ''))) {
    var sid = String(body.store_id);
    if (/^\d{1,12}$/.test(sid) && props().getProperty('tok_' + sid)) {
      if (!conferirDesinstalacao(sid)) props().setProperty('verif_' + sid, String(Date.now()));   // confere de novo no relógio
    }
  }
  return json({ ok: true });
}

/** Apaga a chave só se a Nuvemshop responder 401 (chave revogada). Devolve true se apagou. */
function conferirDesinstalacao(id) {
  var p = props(), tok = p.getProperty('tok_' + id);
  if (!tok) { p.deleteProperty('verif_' + id); return true; }
  var cod = 0;
  try {
    cod = UrlFetchApp.fetch('https://api.nuvemshop.com.br/2025-03/' + id + '/store', {
      headers: { 'Authentication': 'bearer ' + tok, 'User-Agent': UA }, muteHttpExceptions: true }).getResponseCode();
  } catch (err) {}
  if (cod !== 401) return false;
  p.deleteProperty('tok_' + id); p.deleteProperty('verif_' + id);
  var sh = planilha(), r = linhaDaLoja(sh, id);
  if (r) { sh.getRange(r, 6).setValue('NÃO'); sh.getRange(r, 9, 1, 2).setValues([['App desinstalado', agora()]]); }
  return true;
}

/** Desinstalações avisadas e ainda não confirmadas: tenta por 3 dias e desiste. */
function conferirPendentes() {
  var p = props(), todas = p.getProperties();
  Object.keys(todas).filter(function (k) { return k.indexOf('verif_') === 0; }).slice(0, 20).forEach(function (k) {
    if (!conferirDesinstalacao(k.slice(6)) && Date.now() - Number(todas[k]) > 3 * 86400000) p.deleteProperty(k);
  });
}

/* ------------------------------------------------------------------ GitHub */
function acionarGithub(arquivo, entradas) {
  var p = props(), tok = p.getProperty('GITHUB_TOKEN'), repo = p.getProperty('GITHUB_REPO');
  if (!tok || !repo) return 'sem GITHUB_TOKEN/GITHUB_REPO';
  if (typeof entradas !== 'object') entradas = { loja: String(entradas) };
  try {
    var r = UrlFetchApp.fetch('https://api.github.com/repos/' + repo + '/actions/workflows/' + arquivo + '/dispatches', {
      method: 'post', contentType: 'application/json', muteHttpExceptions: true,
      headers: { Authorization: 'Bearer ' + tok, Accept: 'application/vnd.github+json', 'User-Agent': UA },
      payload: JSON.stringify({ ref: 'main', inputs: entradas })
    });
    return r.getResponseCode() === 204 ? 'ok' : ('HTTP ' + r.getResponseCode() + ' ' + r.getContentText().slice(0, 200));
  } catch (err) { return String(err); }
}

/* ------------------------------------------------------------------ Relógio (substitui o agendamento do GitHub) */
/** De hora em hora: se houver loja conectada e ainda não montada, manda o robô montar. */
function tarefaHoraria() {
  try { conferirPendentes(); } catch (err) { Logger.log('pendentes: ' + err); }
  var sh = planilha(), n = sh.getLastRow() - 1;
  if (n < 1) return;
  var vals = sh.getRange(2, 1, n, COLS.length).getValues();
  var pendente = vals.some(function (v) {
    return v[0] && String(v[5]).toUpperCase() !== 'NÃO' && String(v[7]).toUpperCase() === 'NÃO';
  });
  if (pendente) Logger.log('montar: ' + acionarGithub('montar.yml', { loja: 'PENDENTES', simular: 'false' }));
}

/** A cada 3 horas: produtos novos, estoque, esgotados e descrições. */
function tarefa3Horas() {
  Logger.log('sincronizar: ' + acionarGithub('sincronizar.yml', { simular: 'false' }));
}

/** Rode uma vez pelo editor para ligar o relógio (e de novo se quiser recriar). */
function instalarAgendamentos() {
  ScriptApp.getProjectTriggers().forEach(function (t) {
    if (['tarefaHoraria', 'tarefa3Horas'].indexOf(t.getHandlerFunction()) >= 0) ScriptApp.deleteTrigger(t);
  });
  ScriptApp.newTrigger('tarefaHoraria').timeBased().everyHours(1).create();
  ScriptApp.newTrigger('tarefa3Horas').timeBased().everyHours(3).create();
  Logger.log('Agendamentos ligados. Teste do token GitHub: ' + acionarGithub('montar.yml', { loja: 'PENDENTES', simular: 'true' }));
}

/** Rode uma vez pelo editor para criar a planilha e autorizar o script. */
function configurar() {
  var sh = planilha();
  Logger.log('Planilha: ' + sh.getParent().getUrl());
}
