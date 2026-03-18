# Pipeline MongoDB -> Redis no Radar Combustível

Este documento resume o fluxo do projeto e as decisões técnicas adotadas.

## Fluxo dos dados

1. `init/mongo_seed.py` gera documentos no MongoDB com:
   - cadastro de postos
   - snapshots iniciais de preço por combustível
   - eventos de atualização de preço
   - eventos de busca por bairro e combustível
   - avaliações
2. `pipeline/mongodb_consumer.py` processa o backfill e depois acompanha o `Change Stream`.
3. Cada evento é normalizado em `pipeline/event_transformer.py`.
4. O consumidor atualiza o Redis com:
   - `Hash` para o estado resumido do posto
   - `Sorted Set` para menor preço, buscas e variação de preço
   - `Geo` para proximidade
   - `TimeSeries` para evolução do preço
5. `queries/data-view.py` lê apenas do Redis e monta o dashboard.

## Por que essas estruturas

- `Hash`: leitura rápida do resumo do posto e do combustível.
- `Sorted Set`: ideal para ranking e ordenação por preço.
- `Geo`: busca por raio e proximidade de localização.
- `TimeSeries`: acompanhamento da evolução do preço por janela de tempo.
- `RediSearch`: combina filtro por bairro, combustível e ordenação por preço.

## Consultas que o projeto responde

- Quais postos estão com menor preço por combustível e bairro?
- Quais bairros estão concentrando mais buscas?
- Quais combustíveis estão sendo mais procurados?
- Quais postos tiveram maior variação recente de preço?
- Quais postos estão próximos de um ponto de referência?

## Observabilidade e demo

O projeto imprime no terminal:

- evento lido do MongoDB
- atualização feita no Redis
- ranking ou série afetada

Isso facilita a demonstração em sala e também ajuda a gerar capturas para o PDF final.
