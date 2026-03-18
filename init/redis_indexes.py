import re
import os
from typing import Dict

from dotenv import load_dotenv
from pymongo import MongoClient
from redis import Redis
from redis.commands.search.field import GeoField, NumericField, TagField, TextField
from redis.commands.search.index_definition import IndexDefinition, IndexType

load_dotenv()

MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017/?directConnection=true")
REDIS_HOST = os.getenv("REDIS_HOST", "localhost")
REDIS_PORT = int(os.getenv("REDIS_PORT", "6379"))

DB_NAME = "radar_combustivel"
COLLECTION_NAME = "events"


def numeric_station_id(value: str) -> str:
    match = re.search(r"(\d+)$", value or "")
    return match.group(1) if match else value


def load_station_snapshot() -> Dict[str, dict]:
    mongo = MongoClient(MONGO_URI)
    col = mongo[DB_NAME][COLLECTION_NAME]
    pipeline = [
        {"$match": {"type": {"$in": ["station_snapshot", "price_update"]}}},
        {"$sort": {"ts": -1}},
        {
            "$group": {
                "_id": {"station_id": "$station_id", "fuel_type": "$fuel_type"},
                "station_name": {"$first": "$station_name"},
                "brand": {"$first": "$brand"},
                "neighborhood": {"$first": "$neighborhood"},
                "city": {"$first": "$city"},
                "lat": {"$first": "$lat"},
                "lon": {"$first": "$lon"},
                "fuel_type": {"$first": "$fuel_type"},
                "price": {"$first": "$price"},
                "stars": {"$first": "$stars"},
            }
        },
    ]
    out = {}
    for row in col.aggregate(pipeline):
        rid = row["_id"]["station_id"]
        fuel_type = row["_id"]["fuel_type"]
        out[f"{rid}:{fuel_type}"] = row
    return out


def main() -> None:
    redis = Redis(host=REDIS_HOST, port=REDIS_PORT, decode_responses=True)
    snapshot = load_station_snapshot()

    # Seed hash documents: posto:{id}:{fuel}
    for _composite_id, item in snapshot.items():
        rid = item["_id"]["station_id"]
        simple_id = numeric_station_id(rid)
        fuel_type = item["_id"]["fuel_type"]
        key = f"posto:{simple_id}:{fuel_type}"
        redis.hset(
            key,
            mapping={
                "station_id": rid,
                "station_num": simple_id,
                "station_name": item.get("station_name", ""),
                "brand": item.get("brand", ""),
                "neighborhood": item.get("neighborhood", ""),
                "city": item.get("city", ""),
                "fuel_type": fuel_type,
                "stars": float(item.get("stars", 4.0)),
                "avg_rating": float(item.get("stars", 4.0)),
                "price": float(item.get("price", 0.0)),
                "price_delta": 0.0,
                "location": f"{item.get('lon', 0)},{item.get('lat', 0)}",
                "lat": float(item.get("lat", 0.0)),
                "lon": float(item.get("lon", 0.0)),
            },
        )

        redis.zadd(f"ranking:precos:{fuel_type}", {key: float(item.get("price", 0.0))})
        redis.execute_command("GEOADD", "geo:postos", item.get("lon", 0), item.get("lat", 0), simple_id)
        try:
            redis.execute_command(
                "TS.CREATE",
                f"ts:posto:{simple_id}:{fuel_type}:price",
                "RETENTION",
                604800000,
                "DUPLICATE_POLICY",
                "LAST",
                "LABELS",
                "station_id",
                simple_id,
                "fuel_type",
                fuel_type,
                "metric",
                "price",
            )
        except Exception:
            pass

    # Recreate RediSearch index (idempotent for lab reruns)
    try:
        redis.execute_command("FT.DROPINDEX", "idx:postos", "DD")
    except Exception:
        pass

    redis.ft("idx:postos").create_index(
        fields=[
            TextField("station_name", weight=2.0),
            TagField("station_id"),
            TagField("station_num"),
            TagField("brand"),
            TagField("neighborhood"),
            TagField("city"),
            TagField("fuel_type"),
            NumericField("stars", sortable=True),
            NumericField("avg_rating", sortable=True),
            NumericField("price", sortable=True),
            NumericField("price_delta", sortable=True),
            GeoField("location"),
        ],
        definition=IndexDefinition(prefix=["posto:"], index_type=IndexType.HASH),
    )

    print(
        f"[REDIS] idx:postos criado com {len(snapshot)} documentos. "
        f"Chave geo:postos e rankings de preco inicializados."
    )


if __name__ == "__main__":
    main()
