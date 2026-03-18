# Radar Combustível - MongoDB -> Redis

Projeto final da disciplina: pipeline de dados em tempo quase real para o caso Radar Combustível.

## Objetivo

Capturar eventos de postos, buscas, avaliações e atualizações de preço no MongoDB e refletir esses dados no Redis para consultas rápidas, rankings e visualização simples.

## Arquitetura

```text
MongoDB (events)
    -> pipeline/mongodb_consumer.py
    -> Redis (Hashes, Sorted Sets, Geo, TimeSeries)
    -> queries/data-view.py (Streamlit)
```

## O que o projeto entrega

- Menores preços por combustível e bairro
- Ranking de bairros e combustíveis mais buscados
- Postos próximos por geolocalização
- Variação recente de preço
- Série temporal do preço por posto e combustível

## Estruturas Redis usadas

- `Hash` para dados resumidos do posto e do combustível
- `Sorted Set` para ranking de menor preço, buscas e variação
- `Geo` para consulta por proximidade
- `TimeSeries` para evolução do preço ao longo do tempo
- `RediSearch` para filtros por bairro, combustível, cidade e ordenação por preço

## Principais arquivos

- `init/mongo_seed.py` - popula o MongoDB com postos e eventos fake
- `init/redis_indexes.py` - cria índices e massa inicial no Redis
- `pipeline/mongodb_consumer.py` - consome eventos e atualiza o Redis
- `pipeline/event_transformer.py` - normaliza os eventos
- `queries/data-view.py` - dashboard em Streamlit
- `queries/redis_reader.py` - consultas de demonstração no terminal

## Como executar

1. Suba a infraestrutura:

```bash
docker-compose up -d
```

2. Instale as dependências:

```bash
pip install -r requirements.txt
```

3. Popule o MongoDB:

```bash
python init/mongo_seed.py
```

4. Crie os índices e a massa inicial no Redis:

```bash
python init/redis_indexes.py
```

5. Inicie o consumidor:

```bash
python pipeline/mongodb_consumer.py
```

6. Abra o dashboard:

```bash
streamlit run queries/data-view.py
```

## Consultas de exemplo

- Menor preço por combustível:

```python
redis.ft("idx:postos").search(Query("@fuel_type:{etanol}").sort_by("price", asc=True))
```

- Postos próximos:

```python
redis.execute_command("GEOSEARCH", "geo:postos", "FROMLONLAT", -46.6333, -23.5505, "BYRADIUS", 5, "km")
```

- Série temporal do preço:

```python
redis.execute_command("TS.RANGE", "ts:posto:245:etanol:price", "-", "+", "AGGREGATION", "last", "60000")
```

## Observação para o PDF

O PDF final deve incluir:

- diagrama da arquitetura
- prints do dashboard
- prints da execução do consumer e das consultas
- explicação das escolhas de Redis
