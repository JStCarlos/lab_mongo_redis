import re
from typing import Any, Dict


def _extract_numeric_id(value: str) -> str:
    match = re.search(r"(\d+)$", value or "")
    return match.group(1) if match else value


def normalize_event(raw: Dict[str, Any]) -> Dict[str, Any]:
    event_type = str(raw.get("type", "")).strip().lower()
    station_id = str(raw.get("station_id", "")).strip()
    station_num = _extract_numeric_id(station_id) if station_id else ""

    ts = int(raw.get("ts") or 0)
    if ts <= 0:
        raise ValueError("Evento sem timestamp valido (ms).")

    return {
        "type": event_type,
        "ts": ts,
        "user_id": str(raw.get("user_id", "")).strip(),
        "station_id": station_id,
        "station_num": station_num,
        "station_name": str(raw.get("station_name", "")).strip(),
        "brand": str(raw.get("brand", "")).strip(),
        "neighborhood": str(raw.get("neighborhood", "")).strip(),
        "city": str(raw.get("city", "")).strip(),
        "lat": float(raw.get("lat", 0.0) or 0.0),
        "lon": float(raw.get("lon", 0.0) or 0.0),
        "fuel_type": str(raw.get("fuel_type", "")).strip(),
        "price": float(raw.get("price", 0.0) or 0.0),
        "price_delta": float(raw.get("price_delta", 0.0) or 0.0),
        "stars": float(raw.get("stars", 0.0) or 0.0),
        "search_term": str(raw.get("search_term", "")).strip(),
    }


def hash_key(event: Dict[str, Any]) -> str:
    return f"posto:{event['station_num']}:{event['fuel_type']}"


def ts_key(event: Dict[str, Any]) -> str:
    return f"ts:posto:{event['station_num']}:{event['fuel_type']}:price"


def station_geo_key() -> str:
    return "geo:postos"


def price_ranking_key(event: Dict[str, Any]) -> str:
    return f"ranking:precos:{event['fuel_type']}"


def search_neighborhood_ranking_key() -> str:
    return "ranking:buscas:bairros"


def search_fuel_ranking_key() -> str:
    return "ranking:buscas:combustiveis"


def variation_ranking_key() -> str:
    return "ranking:variacao:preco"
