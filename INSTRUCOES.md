# Instruções: AI Edge Projeto 1, previsão de preço de anúncios do Airbnb em Londres

## Pré-requisitos
- Python 3.10 ou superior (desenvolvido em 3.13)
- VS Code ou qualquer ambiente Jupyter

## 1. Instalar dependências
```
pip install -r requirements.txt
```
O requirements.txt fixa as versões usadas no desenvolvimento. A compatibilidade entre os pins foi conferida nos metadados do PyPI; não foi feito um clean install independente, então versões um pouco diferentes no seu ambiente devem funcionar. Para comparar com o ambiente do grupo, rode `pip freeze`.

## 2. Baixar os dados (não incluídos neste repositório)
Baixe uma vez do Inside Airbnb e salve na pasta `data/` (ignorada pelo git):
- `data/london_listings_2026-09-17.csv.gz` <- https://data.insideairbnb.com/united-kingdom/england/london/2026-09-17/data/listings.csv.gz

Política do Inside Airbnb: baixar uma vez, não republicar os dados, citar a fonte.

## 3. Rodar os notebooks em ordem
1. `01_london_price_baseline.ipynb`: prepara a base, divide treino/teste por anfitrião e treina os modelos tabulares. Salva `data/london_base.csv.gz`.
2. `02_london_text_embeddings.ipynb`: embeddings do texto dos anúncios e modelo final (tabular + texto). Salva `data/london_test_predictions.csv`.
3. `03_host_use_cases.ipynb`: demonstração de uso pelo anfitrião (faixa de erro típico, anúncios comparáveis, exemplos do teste). Usa os arquivos salvos por 01 e 02 e não treina nenhum modelo novo.

## Ressalvas
- Os números reportados vêm da execução de 20 Nov 2026 no ambiente do grupo.
- A divisão treino/teste é por anfitrião; as previsões do teste vêm de modelos treinados só no treino.
- O alvo é a cotação (asking price) de uma estadia específica, não um preço ideal nem receita. O modelo não vê demanda, ocupação, fotos ou avaliações.

## Fonte dos dados
Inside Airbnb. (2026). London Airbnb listings data, September 2026 [Data set]. https://insideairbnb.com/get-the-data/

(O starter original de Boston está em `draft/`, fora do fluxo atual.)
