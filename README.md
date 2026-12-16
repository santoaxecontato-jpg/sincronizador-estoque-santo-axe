# Sincronizador de estoque Santo Axé → lojas dos revendedores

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

---

# Montar a loja de um revendedor novo (produtos + fotos)

1. **Produtos:** no painel Nuvemshop **do revendedor**, abra **Produtos › Importar e exportar** e importe a planilha
   exportada da loja Santo Axé, com a coluna "Identificador URL" vazia. Todos os dados entram: nome, descrição, categorias,
   preço, peso, medidas, SKU, estoque etc. **As fotos não entram por planilha.** Elas vêm no passo 3.
2. **Token:** o revendedor cria o aplicativo sob medida (**Produtos: leitura e escrita**). Você cadastra o segredo `LOJA_NOME` aqui.
3. **Fotos:** abra **Actions › Copiar fotos para loja do revendedor › Run workflow** e informe o nome do segredo (ex.: `LOJA_LUZ_DO_CAMINHO`).
   - Rode primeiro com **"Só simular"** marcado para ver quantos produtos vão receber foto.
   - Depois rode com a opção desmarcada.
   - O robô copia **as mesmas fotos da loja Santo Axé**, todas e na mesma ordem, produto por produto, pelo SKU. Se o produto
     não tiver foto na Santo Axé, ele usa a foto do repositório de fotos no GitHub.
   - Produtos que já têm foto não são tocados. Se a execução parar no meio, é só rodar de novo: ela continua de onde parou.
   - Leva cerca de 30 a 60 minutos para uma loja inteira, por causa do limite de 2 requisições por segundo da Nuvemshop.
4. A partir daí, o **Sincronizar estoque** diário mantém o estoque igual ao da Santo Axé.
