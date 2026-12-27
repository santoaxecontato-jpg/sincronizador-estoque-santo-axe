# Santo Axé Revenda: lojas Nuvemshop dos revendedores montadas e sincronizadas

## Como funciona (app de parceiro, vale inclusive para o plano gratuito)

1. O revendedor abre o **link de instalação** do app "Santo Axé Revenda" e clica em **Aceitar**.
2. O **Conector** (Google Apps Script, pasta `conector/`) recebe a autorização. Ele guarda a chave da loja e coloca o revendedor
   na planilha **Revendedores Santo Axé**, no seu Google Drive.
3. Em até 1 hora (o **relógio do Conector** verifica de hora em hora se há loja nova), o robô **Montar loja de revendedor** cria na loja dele todas as categorias e todos os produtos da Santo Axé.
   Os produtos levam nome, descrição, variações, preço, peso, medidas, SKU, código de barras, tags, SEO, estoque e **as mesmas fotos**.
   Quando o produto não tem foto na Santo Axé, o robô usa a do GitHub.
4. **A cada 3 horas** (disparado pelo relógio do Conector; o GitHub só tem uma rodada diária de reserva), o robô **Sincronizar estoque**:
   - cria nas lojas os **produtos novos** da Santo Axé;
   - copia o **estoque**. Item esgotado na Santo Axé fica com estoque 0 ("Esgotado") na loja do revendedor;
   - deixa **"Esgotado"** o produto que **saiu** da loja Santo Axé.
5. **Descrição:** nos produtos vinculados, a descrição acompanha a da Santo Axé, sem o nome Santo Axé. O robô só envia quando
   a descrição muda na loja Santo Axé, nas rodadas de 3 em 3 horas. Uma edição que o revendedor fizer na descrição é sobrescrita
   apenas quando você alterar a descrição daquele produto na sua loja.
6. **Preço:** entra só na montagem (preço de varejo da Santo Axé). Depois disso, o revendedor fica livre para mudar o preço à mão
   e o robô não mexe mais. Mantenha a coluna "Preço" da planilha vazia.
7. **Proteção:**
   - o robô guarda em `dados/registro.json` cada produto que criou em cada loja. Se o revendedor apagar o produto ou mudar
     o SKU dele, o robô **não cria de novo** e continua sincronizando o estoque pelo SKU original;
   - produtos próprios do revendedor, com SKU que nunca existiu na Santo Axé, **nunca são tocados**.

### Planilha "Revendedores" (controle)
| Coluna | Para que serve |
|---|---|
| Ativo | `NÃO` pausa o robô para essa loja |
| Preço | vazio = só estoque · `preco` = preço igual ao da Santo Axé · `preco+30%` = com margem |
| Montada / Último status | preenchidas pelo robô a cada execução |

### Segredos do GitHub (Settings › Secrets and variables › Actions)
| Nome | Valor |
|---|---|
| `CONECTOR_URL` | endereço do Conector publicado (termina em `/exec`) |
| `CONECTOR_CHAVE` | a mesma senha longa da propriedade `CHAVE_ROBO` do Conector |

Lojas antigas, conectadas por **aplicativo sob medida**, continuam funcionando pelos segredos `ORIGEM` e `LOJA_*` (ver abaixo).

---
## Detalhes do sincronizador de estoque

Todo dia às **03:17** (horário de Brasília), o robô faz o seguinte:

1. Lê o estoque de todos os produtos da loja **Santo Axé** (Nuvemshop).
2. Em cada loja de revendedor vinculada, procura os produtos com o **mesmo SKU**.
3. Copia o estoque. Item **esgotado** na Santo Axé fica com **estoque 0 (Esgotado)** na loja do revendedor e volta sozinho quando o estoque voltar.

**Opcional, por revendedor:** atualizar também o **preço** com base no preço da Santo Axé, igual ou com uma margem em %. Sem essa opção, o robô mexe só no estoque.

O robô nunca mexe em nome, descrição, fotos ou visibilidade. Produtos do revendedor com SKU que não existe na Santo Axé não são alterados.

---

## 1. Gerar o token de uma loja (Santo Axé ou revendedor)

No painel da Nuvemshop da loja:

1. Menu lateral, **Aplicativos**, depois **Aplicativos sob medida**.
2. Clique em **Criar aplicativo sob medida**. Use o nome `Sincronizador Santo Axé`.
3. Em **Perfis de acesso**, deixe **só Produtos**:
   - na loja Santo Axé, basta **leitura**;
   - na loja do revendedor, marque **leitura e escrita**.
4. Clique em **Salvar**. Depois abra o aplicativo, clique em **Revelar** e copie o token. Ele só aparece uma vez. Também dá para usar **Compartilhar token**, que gera um link para enviar.

> Esse recurso não existe no plano **Começo** da Nuvemshop.

## 2. Vincular a loja no GitHub (segredos)

Neste repositório, abra **Settings**, depois **Secrets and variables**, depois **Actions**, e clique em **New repository secret**.

| Nome do segredo | Valor (endereço da loja, um espaço, o token) |
|---|---|
| `ORIGEM` | `santoaxeoficial.com.br SEU_TOKEN_DA_SANTO_AXE` |
| `LOJA_NOME_DA_LOJA` | `lojadorevendedor.com.br TOKEN_DO_REVENDEDOR` |

- Crie um segredo `LOJA_...` para cada revendedor, por exemplo `LOJA_LUZ_DO_CAMINHO`.
- **Opção de preço:** acrescente uma terceira parte no fim do valor do segredo, separada por espaço:

  | Final do valor | O que o robô faz |
  |---|---|
  | *(nada)* | Só estoque |
  | `preco` | Estoque + preço **igual** ao da Santo Axé |
  | `preco+20%` | Estoque + preço da Santo Axé **com 20% a mais** |
  | `preco-5%` | Estoque + preço da Santo Axé **com 5% a menos** |

  Exemplo: `lojadorevendedor.com.br TOKEN preco+30%`. Para mudar a opção, edite o segredo (**Update**) e cole o valor completo de novo.
- No lugar do endereço, você também pode usar o ID numérico da loja. O robô descobre o ID sozinho pelo endereço.
- **Para desvincular** um revendedor, apague o segredo dele.

## 3. Testar e acompanhar

- Abra a aba **Actions**, escolha **Sincronizar estoque** e clique em **Run workflow**.
  - Com **"Só simular"** marcado, que é o padrão, o robô mostra o que mudaria sem gravar nada.
  - Desmarque essa opção para rodar de verdade na hora.
- Cada execução mostra um resumo por loja e anexa o arquivo **relatorio.csv**, com o estoque de antes e depois de cada SKU, as falhas e os SKUs que não existem na Santo Axé.
- Se alguma loja falhar (token errado, permissão faltando), a execução fica vermelha e o GitHub manda um e-mail. As outras lojas são atualizadas normalmente.

## Regras

Quando a opção de preço está ligada, o robô copia o preço normal da variante. Preço promocional não é alterado.

| Situação na Santo Axé | Na loja do revendedor |
|---|---|
| Estoque N | Estoque N |
| Esgotado (0) | Estoque 0, aparece como "Esgotado" |
| Sem controle de estoque (infinito) | Não altera, exceto se estiver 0: nesse caso vai para 100 |
| SKU não existe | Não altera e aparece no relatório |

Limites da API Nuvemshop respeitados: até 2 requisições por segundo e até 50 variantes por gravação. Só grava os itens cujo estoque mudou.

### Relógio e segurança
- O relógio fica no Conector (Apps Script): gatilhos `tarefaHoraria` e `tarefa3Horas`, criados pela função `instalarAgendamentos`.
  Ele usa a propriedade `GITHUB_TOKEN`, um token fine-grained sem expiração, só deste repositório, com Actions: Read and write.
- **IPs permitidos (Portal de Parceiros › app 59284):** bloqueio ativado para as redes AS8075 (GitHub Actions/Azure), AS16509 e AS14618 (GitHub Actions/Amazon AWS, desde 19/12)
  e AS15169 (Google), apenas dos EUA.

## Desempenho e segurança (repositório público)
- Na rotina automática cada loja é lida **uma vez só por rodada** (`CACHE_PRODUTOS`): montagem, estoque e fotos reaproveitam a mesma leitura. Se a montagem cria produtos, a leitura daquela loja é refeita.
- A verificação de fotos roda **no máximo 1x por dia** (`FOTOS_INTERVALO_H=20`) e só coloca foto em produto que está **sem nenhuma foto**; produto com foto nunca é alterado.
- O repositório pode ser público: tokens e chaves ficam só nos Segredos do GitHub e nas propriedades do Conector do Google. Os tokens recebidos do Conector são mascarados nos logs (`::add-mask::`). E-mails e dados dos revendedores ficam só na planilha do Google.

## Preços da loja Santo Axé

`dados/precos.json` guarda, por SKU, `[preço anterior, preço certo]` (só preço de venda, nunca custo). Ao mudar o arquivo, a tarefa **Atualizar preços da loja Santo Axé** grava os aumentos na loja principal, e confere todo dia. Só troca quando o preço da loja é igual ao anterior; o que estiver diferente aparece no relatório.
