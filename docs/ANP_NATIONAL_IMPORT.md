# Cadastro nacional e preços observados da ANP

## Fontes e limites

- Cadastro nacional de revendedores em operação: CSV oficial da ANP e API `https://revendedoresapi.anp.gov.br/v1/combustivel`. O CNPJ identifica o revendedor; as coordenadas vêm da API e podem faltar ou exigir revisão.
- Preços por posto: planilha semanal da ANP. Ela é uma **amostra**, não uma lista de preços de todos os postos. Cada valor conserva o dia de coleta e a origem ANP. Não é uma contribuição comunitária e não concede pontos, confirmação ou alerta comunitário.
- A planilha de 22 a 28/11/2026 tem 19.424 linhas, 16.303 observações dos seis combustíveis suportados e 4.361 postos distintos com esses combustíveis. Das observações, 15.969 têm CNPJ no cadastro nacional de 30/11/2026. GLP fica fora do aplicativo.
- O cadastro de 30/11/2026 tem 45.858 CNPJs. A API devolveu coordenadas para 39.184; um ponto fora dos limites amplos do Brasil e pontos repetidos são retidos para revisão. Registros sem localização verificada permanecem no catálogo privado e não viram marcadores.

Fontes: [cadastro](https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/dados-cadastrais-dos-revendedores-varejistas-de-combustiveis-automotivos), [API](https://revendedoresapi.anp.gov.br/v1/combustivel), [pesquisa semanal](https://www.gov.br/anp/pt-br/assuntos/precos-e-defesa-da-concorrencia/arquivos-precos/levantamento-de-precos-de-combustiveis-ultimas-semanas-pesquisadas).

## Preparação e conferência

1. Fazer backup restaurável da homologação e conferir as migrações `202611120001` a `202611170005` antes de aplicar `202611300001_anp_observed_prices.sql`.
2. Baixar o CSV nacional da página oficial. `python scripts/fetch_anp_national_snapshot.py <csv-oficial> <snapshot.csv>` consulta as 10 páginas da API e falha se a contagem ou o conjunto de CNPJs não coincidir.
3. `python scripts/prepare_anp_national_import.py <snapshot.csv> <diretório> --dry-run` gera 27 transações SQL com `rollback`. Executar os lotes contra uma restauração isolada, conferir contagens por estado, duplicidades, tempo da busca geográfica e espaço no banco. Os SQL de produção são gerados sem `--dry-run` e cada estado é uma transação separada.
4. Baixar a planilha **por posto revendedor** da semana mais recente no site oficial. É possível incluir semanas anteriores para ampliar a cobertura de CNPJs, sempre com a data original de coleta. `python scripts/prepare_anp_price_import.py <saida.sql> <planilha-atual.xlsx> <planilhas-anteriores.xlsx>` gera uma transação de conferência com `rollback`. `--commit` gera a importação. Por padrão, observações com mais de 35 dias são ignoradas; o script também bloqueia a importação se a coleta mais recente tiver mais de 14 dias. Não usar médias municipais como preço de posto.
5. Conferir no banco o número de CNPJs correspondentes, preço e data de alguns postos, distinguir valores ANP de valores da comunidade no aplicativo, e medir busca em áreas densas. Liberar os estados em lotes após essa conferência.

O site da ANP permitiu baixar a planilha semanal pelo navegador, mas a requisição direta fora dele recebeu HTTP 403 em 30/11/2026. A rotina automática de atualização semanal ainda exige um meio de obtenção estável e autorizado. Até lá, a importação semanal é assistida; se a planilha não estiver disponível, os preços existentes conservam a data original e o aviso de falta de atualização.

Em 02/12/2026, as quatro pesquisas semanais de novembro foram cruzadas por CNPJ com os postos visíveis. A cobertura passou de 3.855 para 5.224 postos com preço pesquisado; 1.369 postos ganharam seu primeiro valor. Há 20.033 observações por posto e combustível no banco, com coleta entre 02/11 e 27/11. A maioria dos postos continua sem preço porque não integra a amostra recente da ANP. O aplicativo deve conservar a data e o aviso de preço antigo; não inferir preços a partir de médias por cidade, bandeira ou vizinhança.
