import os
import time
from datetime import datetime
from typing import Any, Dict, List, Tuple

import pandas as pd
import plotly.express as px
import streamlit as st
from dotenv import load_dotenv
from redis import Redis
from redis.commands.search.query import Query

load_dotenv()

REDIS_HOST = os.getenv("REDIS_HOST", "localhost")
REDIS_PORT = int(os.getenv("REDIS_PORT", "6379"))
DEFAULT_CENTER_LON = -46.6333
DEFAULT_CENTER_LAT = -23.5505
DEFAULT_RADIUS_KM = 5.0
FUEL_TYPES = [
    "gasolina_comum",
    "gasolina_aditivada",
    "etanol",
    "diesel_s10",
    "gnv",
]


def get_redis() -> Redis:
    return Redis(host=REDIS_HOST, port=REDIS_PORT, decode_responses=True)


def tag_escape(value: str) -> str:
    return (
        str(value)
        .replace("\\", "\\\\")
        .replace(" ", "\\ ")
        .replace("-", "\\-")
        .replace("{", "\\{")
        .replace("}", "\\}")
        .replace("|", "\\|")
    )


def index_total(redis: Redis) -> int:
    try:
        return int(redis.ft("idx:postos").search(Query("*").paging(0, 1)).total)
    except Exception:
        return 0


def fetch_price_rank(redis: Redis, fuel_type: str, neighborhood: str, limit: int) -> Any:
    query_text = [f"@fuel_type:{{{tag_escape(fuel_type)}}}"]
    if neighborhood.strip():
        query_text.append(f"@neighborhood:{{{tag_escape(neighborhood.strip())}}}")
    query = Query(" ".join(query_text)).sort_by("price", asc=True).paging(0, limit)
    return redis.ft("idx:postos").search(query)


def fetch_single_station(redis: Redis, station_num: str, fuel_type: str) -> Dict[str, Any] | None:
    query = (
        Query(f"@station_num:{{{tag_escape(station_num)}}} @fuel_type:{{{tag_escape(fuel_type)}}}")
        .sort_by("price", asc=True)
        .paging(0, 1)
    )
    result = redis.ft("idx:postos").search(query)
    if not result.docs:
        return None
    doc = result.docs[0]
    return {
        "id": doc.id,
        "station_name": getattr(doc, "station_name", "-"),
        "brand": getattr(doc, "brand", "-"),
        "neighborhood": getattr(doc, "neighborhood", "-"),
        "city": getattr(doc, "city", "-"),
        "fuel_type": getattr(doc, "fuel_type", "-"),
        "price": float(getattr(doc, "price", 0.0)),
        "stars": float(getattr(doc, "stars", 0.0)),
        "price_delta": float(getattr(doc, "price_delta", 0.0)),
        "lat": float(getattr(doc, "lat", 0.0)),
        "lon": float(getattr(doc, "lon", 0.0)),
    }


def ranked_rows(result: Any) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for doc in result.docs:
        rows.append(
            {
                "id": doc.id,
                "station_name": getattr(doc, "station_name", "-"),
                "brand": getattr(doc, "brand", "-"),
                "neighborhood": getattr(doc, "neighborhood", "-"),
                "fuel_type": getattr(doc, "fuel_type", "-"),
                "price": float(getattr(doc, "price", 0.0)),
                "stars": float(getattr(doc, "stars", 0.0)),
                "price_delta": float(getattr(doc, "price_delta", 0.0)),
                "lat": float(getattr(doc, "lat", 0.0)),
                "lon": float(getattr(doc, "lon", 0.0)),
            }
        )
    return rows


def nearby_station_rows(redis: Redis, lon: float, lat: float, radius_km: float, fuel_type: str) -> List[Dict[str, Any]]:
    geo_rows = redis.execute_command(
        "GEOSEARCH",
        "geo:postos",
        "FROMLONLAT",
        lon,
        lat,
        "BYRADIUS",
        radius_km,
        "km",
        "WITHDIST",
        "COUNT",
        10,
        "ASC",
    )
    rows: List[Dict[str, Any]] = []
    for station_num, dist in geo_rows:
        doc = fetch_single_station(redis, str(station_num), fuel_type)
        if not doc:
            continue
        doc["distance_km"] = float(dist)
        rows.append(doc)
    return rows


def price_series(redis: Redis, station_num: str, fuel_type: str) -> List[Tuple[int, float]]:
    key = f"ts:posto:{station_num}:{fuel_type}:price"
    return redis.execute_command("TS.RANGE", key, "-", "+", "AGGREGATION", "last", "60000")


st.set_page_config(page_title="Radar Combustível", layout="wide")
st.title("Radar Combustível")
st.caption("Visualização das estruturas servidas pelo Redis a partir do pipeline MongoDB -> Redis.")

auto_refresh = st.sidebar.toggle("Auto-refresh", value=True)
refresh_seconds = st.sidebar.number_input("Intervalo (segundos)", min_value=2, max_value=60, value=5, step=1)
selected_fuel = st.sidebar.selectbox("Combustível", FUEL_TYPES, index=0)
selected_neighborhood = st.sidebar.text_input("Bairro", value="Pinheiros")
limit_rows = st.sidebar.number_input("Limite", min_value=5, max_value=50, value=10, step=1)
center_lon = st.sidebar.number_input("Longitude", value=DEFAULT_CENTER_LON, format="%.6f")
center_lat = st.sidebar.number_input("Latitude", value=DEFAULT_CENTER_LAT, format="%.6f")
radius_km = st.sidebar.slider("Raio geográfico (km)", min_value=1.0, max_value=15.0, value=DEFAULT_RADIUS_KM, step=1.0)

redis = get_redis()
total_docs = index_total(redis)
unique_neighborhoods = redis.zcard("ranking:buscas:bairros")
unique_fuels = redis.zcard("ranking:buscas:combustiveis")
recent_variations = redis.zcard("ranking:variacao:preco")

col1, col2, col3, col4 = st.columns(4)
col1.metric("Documentos indexados", total_docs)
col2.metric("Bairros com buscas", unique_neighborhoods)
col3.metric("Combustíveis buscados", unique_fuels)
col4.metric("Entradas de variação", recent_variations)

st.subheader("Menores preços por combustível")
price_result = fetch_price_rank(redis, selected_fuel, selected_neighborhood, int(limit_rows))
price_rows = ranked_rows(price_result)
if not price_rows:
    st.info("Sem resultados para os filtros selecionados.")
else:
    df_price = pd.DataFrame(price_rows)
    chart = px.bar(
        df_price.sort_values("price", ascending=True),
        x="price",
        y="station_name",
        color="neighborhood",
        orientation="h",
        title=f"Menores preços - {selected_fuel}",
    )
    st.plotly_chart(chart, use_container_width=True)
    st.dataframe(df_price[["station_name", "brand", "neighborhood", "fuel_type", "price", "stars"]], use_container_width=True, hide_index=True)

st.subheader("Buscas em alta")
left, right = st.columns(2)
with left:
    st.markdown("**Top bairros**")
    bairro_rows = [{"label": k, "score": int(v)} for k, v in redis.zrevrange("ranking:buscas:bairros", 0, 9, withscores=True)]
    if bairro_rows:
        df_bairro = pd.DataFrame(bairro_rows)
        st.plotly_chart(px.bar(df_bairro.sort_values("score"), x="score", y="label", orientation="h"), use_container_width=True)
    else:
        st.info("Ainda sem ranking de bairros.")
with right:
    st.markdown("**Top combustíveis**")
    fuel_rows = [{"label": k, "score": int(v)} for k, v in redis.zrevrange("ranking:buscas:combustiveis", 0, 9, withscores=True)]
    if fuel_rows:
        df_fuel = pd.DataFrame(fuel_rows)
        st.plotly_chart(px.pie(df_fuel, names="label", values="score"), use_container_width=True)
    else:
        st.info("Ainda sem ranking de combustíveis.")

st.subheader("Maiores variações recentes de preço")
variation_rows = [{"key": k, "delta": float(v)} for k, v in redis.zrevrange("ranking:variacao:preco", 0, 9, withscores=True)]
if variation_rows:
    df_variation = pd.DataFrame(variation_rows)
    st.dataframe(df_variation, use_container_width=True, hide_index=True)
else:
    st.info("Sem variações registradas.")

st.subheader("Postos próximos")
nearby_rows = nearby_station_rows(redis, float(center_lon), float(center_lat), float(radius_km), selected_fuel)
if nearby_rows:
    df_nearby = pd.DataFrame(nearby_rows)
    map_df = df_nearby.rename(columns={"lat": "latitude", "lon": "longitude"})[["latitude", "longitude"]]
    st.map(map_df)
    st.dataframe(
        df_nearby[["station_name", "brand", "neighborhood", "fuel_type", "price", "distance_km"]],
        use_container_width=True,
        hide_index=True,
    )
else:
    st.info("Nenhum posto encontrado no raio selecionado.")

st.subheader("Série temporal do preço")
station_num = st.text_input("ID numérico do posto", value="245")
try:
    series = price_series(redis, station_num, selected_fuel)
    if not series:
        st.info(f"Sem dados de time series para `ts:posto:{station_num}:{selected_fuel}:price`.")
    else:
        df_series = pd.DataFrame(series, columns=["ts", "price"])
        df_series["price"] = df_series["price"].astype(float)
        df_series["datetime"] = df_series["ts"].apply(lambda v: datetime.fromtimestamp(v / 1000.0))
        st.plotly_chart(px.line(df_series, x="datetime", y="price", markers=True), use_container_width=True)
        st.dataframe(df_series.tail(15), use_container_width=True, hide_index=True)
except Exception as exc:
    st.error(f"Falha ao montar a serie temporal: {exc}")

if auto_refresh:
    time.sleep(int(refresh_seconds))
    st.rerun()
