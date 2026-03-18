import argparse
import os
import random
import time
from dataclasses import dataclass
from typing import Dict, List
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from faker import Faker
from dotenv import load_dotenv
from pymongo import MongoClient
from pymongo.errors import OperationFailure, PyMongoError

load_dotenv()


fake = Faker("pt_BR")
RANDOM = random.Random(42)

MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017/?directConnection=true")
LOCALHOST_DIRECT_URI = "mongodb://localhost:27017/?directConnection=true"
DB_NAME = "radar_combustivel"
COLLECTION_NAME = "events"

NEIGHBORHOODS = [
    "Pinheiros",
    "Vila_Madalena",
    "Itaim_Bibi",
    "Moema",
    "Perdizes",
    "Tatuape",
    "Santana",
    "Aclimacao",
    "Consolacao",
    "Brooklin",
]

BRANDS = ["Petrobras", "Shell", "Ipiranga", "ALE", "Rodoil", "BR"]
FUEL_TYPES = [
    "gasolina_comum",
    "gasolina_aditivada",
    "etanol",
    "diesel_s10",
    "gnv",
]
CITY = "Sao_Paulo"


@dataclass
class Station:
    station_id: str
    station_name: str
    brand: str
    neighborhood: str
    city: str
    lat: float
    lon: float
    base_rating: float
    fuel_prices: Dict[str, float]


def get_client() -> MongoClient:
    return MongoClient(MONGO_URI)


def with_direct_connection(uri: str) -> str:
    parts = urlsplit(uri)
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    query["directConnection"] = "true"
    new_query = urlencode(query)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, new_query, parts.fragment))


def without_replicaset(uri: str) -> str:
    parts = urlsplit(uri)
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    query.pop("replicaSet", None)
    new_query = urlencode(query)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, new_query, parts.fragment))


def candidate_uris() -> List[str]:
    candidates: List[str] = []
    primary = with_direct_connection(MONGO_URI)
    candidates.append(primary)

    # Running on host OS: container DNS name "mongo" is usually unresolved.
    if "mongo:27017" in primary:
        host_safe = primary.replace("mongo:27017", "localhost:27017")
        candidates.append(without_replicaset(host_safe))

    candidates.append(without_replicaset(LOCALHOST_DIRECT_URI))

    unique: List[str] = []
    for uri in candidates:
        if uri not in unique:
            unique.append(uri)
    return unique


def get_client_with_fallback() -> MongoClient:
    """
    Try configured URI and host-safe fallbacks.
    """
    last_exc: Exception | None = None
    for uri in candidate_uris():
        client = MongoClient(uri, serverSelectionTimeoutMS=5000, connectTimeoutMS=5000)
        try:
            client.admin.command("ping")
            return client
        except PyMongoError as exc:
            client.close()
            last_exc = exc
    tried = " | ".join(candidate_uris())
    raise RuntimeError(f"Nao foi possivel conectar ao MongoDB. URIs testadas: {tried}") from last_exc


def ensure_replicaset(client: MongoClient) -> None:
    admin = client.admin
    try:
        admin.command("replSetGetStatus")
    except OperationFailure:
        try:
            admin.command("replSetInitiate", {"_id": "rs0", "members": [{"_id": 0, "host": "localhost:27017"}]})
            time.sleep(2)
        except OperationFailure:
            # Replica set may already be initiating/running
            pass


def random_sp_location() -> tuple[float, float]:
    lat = -23.70 + RANDOM.random() * 0.30
    lon = -46.80 + RANDOM.random() * 0.30
    return round(lat, 6), round(lon, 6)


def build_stations(count: int) -> List[Station]:
    stations: List[Station] = []
    for i in range(1, count + 1):
        neighborhood = RANDOM.choice(NEIGHBORHOODS)
        lat, lon = random_sp_location()
        base_prices = {
            "gasolina_comum": round(RANDOM.uniform(5.39, 6.79), 2),
            "gasolina_aditivada": round(RANDOM.uniform(5.59, 6.99), 2),
            "etanol": round(RANDOM.uniform(3.59, 4.79), 2),
            "diesel_s10": round(RANDOM.uniform(5.79, 7.49), 2),
            "gnv": round(RANDOM.uniform(4.29, 5.79), 2),
        }
        stations.append(
            Station(
                station_id=f"pst_{i:03d}",
                station_name=f"{fake.street_name()} Posto",
                brand=RANDOM.choice(BRANDS),
                neighborhood=neighborhood,
                city=CITY,
                lat=lat,
                lon=lon,
                base_rating=round(RANDOM.uniform(3.2, 5.0), 1),
                fuel_prices=base_prices,
            )
        )
    return stations


def station_snapshot_events(stations: List[Station], base_ts: int) -> List[dict]:
    snapshots: List[dict] = []
    offset = 0
    for station in stations:
        for fuel_type in FUEL_TYPES:
            offset += 1
            snapshots.append(
                {
                    "type": "station_snapshot",
                    "ts": base_ts + offset,
                    "user_id": "system",
                    "station_id": station.station_id,
                    "station_name": station.station_name,
                    "brand": station.brand,
                    "neighborhood": station.neighborhood,
                    "city": station.city,
                    "lat": station.lat,
                    "lon": station.lon,
                    "fuel_type": fuel_type,
                    "price": station.fuel_prices[fuel_type],
                    "stars": station.base_rating,
                    "search_term": "",
                }
            )
    return snapshots


def make_event(stations: List[Station], base_ts: int) -> dict:
    station = RANDOM.choice(stations)
    event_type = RANDOM.choices(["price_update", "search", "rating"], weights=[60, 25, 15], k=1)[0]
    ts = base_ts + RANDOM.randint(0, 3_600_000)
    fuel_type = RANDOM.choice(FUEL_TYPES)

    event = {
        "type": event_type,
        "ts": ts,
        "user_id": f"usr_{RANDOM.randint(1, 25000)}",
        "station_id": station.station_id,
        "station_name": station.station_name,
        "brand": station.brand,
        "neighborhood": station.neighborhood,
        "city": station.city,
        "lat": station.lat,
        "lon": station.lon,
        "fuel_type": fuel_type,
        "price": round(station.fuel_prices[fuel_type], 2),
        "stars": station.base_rating,
        "search_term": f"{fuel_type} {station.neighborhood.lower().replace('_', ' ')}",
    }

    if event_type == "price_update":
        delta = RANDOM.uniform(-0.39, 0.39)
        station.fuel_prices[fuel_type] = round(max(3.0, station.fuel_prices[fuel_type] + delta), 2)
        event["price"] = station.fuel_prices[fuel_type]
        event["price_delta"] = round(delta, 2)
        event["search_term"] = ""
    elif event_type == "search":
        event["fuel_type"] = RANDOM.choice(FUEL_TYPES)
        event["neighborhood"] = RANDOM.choice(NEIGHBORHOODS)
        event["search_term"] = f"preco {event['fuel_type']} {event['neighborhood'].lower().replace('_', ' ')}"
        event["price"] = 0.0
    elif event_type == "rating":
        event["stars"] = round(RANDOM.uniform(1.0, 5.0), 1)
        event["price_delta"] = 0.0

    return event


def seed_initial(stations_count: int = 300, events_count: int = 10_000) -> None:
    client = get_client_with_fallback()
    ensure_replicaset(client)
    db = client[DB_NAME]
    col = db[COLLECTION_NAME]

    col.delete_many({})
    col.create_index("ts")
    col.create_index("type")
    col.create_index("station_id")
    col.create_index("fuel_type")

    stations = build_stations(stations_count)

    base_ts = int(time.time() * 1000) - 86_400_000
    snapshots = station_snapshot_events(stations, base_ts)
    events = [make_event(stations, base_ts + 3_600_000) for _ in range(events_count)]
    col.insert_many(snapshots + events, ordered=False)

    print(
        f"[SEED] MongoDB populado com {stations_count} postos "
        f"e {events_count} eventos fake."
    )


def stress_insert(events_count: int = 1000) -> None:
    client = get_client_with_fallback()
    ensure_replicaset(client)
    col = client[DB_NAME][COLLECTION_NAME]

    # Build a lightweight in-memory catalog from existing IDs
    distinct_ids = col.distinct("station_id")
    if not distinct_ids:
        seed_initial()
        distinct_ids = col.distinct("station_id")

    stations: List[Station] = []
    for rid in distinct_ids[:1000]:
        sample = col.find_one({"station_id": rid}, sort=[("ts", -1)])
        if not sample:
            continue
        stations.append(
            Station(
                station_id=sample["station_id"],
                station_name=sample.get("station_name", f"Posto {rid}"),
                brand=sample.get("brand", RANDOM.choice(BRANDS)),
                neighborhood=sample.get("neighborhood", RANDOM.choice(NEIGHBORHOODS)),
                city=sample.get("city", CITY),
                lat=float(sample.get("lat", random_sp_location()[0])),
                lon=float(sample.get("lon", random_sp_location()[1])),
                base_rating=float(sample.get("stars", 4.0)),
                fuel_prices={
                    fuel: float(sample.get("price", 5.0)) for fuel in FUEL_TYPES
                },
            )
        )

    now = int(time.time() * 1000)
    events = [make_event(stations, now) for _ in range(events_count)]
    col.insert_many(events, ordered=False)
    print(f"[STRESS] Inseridos {events_count} eventos no MongoDB.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Popula MongoDB com dados fake do Radar Combustivel.")
    parser.add_argument("--stress", action="store_true", help="Insere apenas carga incremental de eventos.")
    parser.add_argument("--events", type=int, default=1000, help="Quantidade de eventos para modo stress.")
    args = parser.parse_args()

    if args.stress:
        stress_insert(events_count=args.events)
    else:
        seed_initial(stations_count=300, events_count=10_000)


if __name__ == "__main__":
    main()
