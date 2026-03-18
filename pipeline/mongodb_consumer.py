import argparse
import os
import time
from typing import Any, Dict

from dotenv import load_dotenv
from pymongo import MongoClient
from redis import Redis
from redis.exceptions import ResponseError

from event_transformer import (
    hash_key,
    normalize_event,
    price_ranking_key,
    search_fuel_ranking_key,
    search_neighborhood_ranking_key,
    station_geo_key,
    ts_key,
    variation_ranking_key,
)

load_dotenv()

MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017/?directConnection=true")
REDIS_HOST = os.getenv("REDIS_HOST", "localhost")
REDIS_PORT = int(os.getenv("REDIS_PORT", "6379"))

DB_NAME = "radar_combustivel"
COLLECTION_NAME = "events"


def ensure_ts_add(redis: Redis, key: str, ts: int, value: int, labels: Dict[str, str]) -> None:
    try:
        # Keep latest value when the same timestamp appears again.
        redis.execute_command("TS.ADD", key, ts, value, "ON_DUPLICATE", "LAST")
    except ResponseError as exc:
        msg = str(exc)
        if "key does not exist" not in msg and "TSDB: the key does not exist" not in msg:
            raise
        redis.execute_command(
            "TS.CREATE",
            key,
            "RETENTION",
            604800000,
            "DUPLICATE_POLICY",
            "LAST",
            "LABELS",
            *sum(([k, v] for k, v in labels.items()), []),
        )
        redis.execute_command("TS.ADD", key, ts, value, "ON_DUPLICATE", "LAST")


def apply_to_redis(redis: Redis, event: Dict[str, Any]) -> None:
    r_hash = hash_key(event)
    mapping = {
        "station_id": event["station_id"],
        "station_num": event["station_num"],
        "station_name": event["station_name"],
        "brand": event["brand"],
        "neighborhood": event["neighborhood"],
        "city": event["city"],
        "fuel_type": event["fuel_type"],
        "lat": event["lat"],
        "lon": event["lon"],
        "location": f"{event['lon']},{event['lat']}",
        "updated_at": event["ts"],
    }

    if event["type"] in {"station_snapshot", "price_update"}:
        current_price = float(redis.hget(r_hash, "price") or event["price"] or 0.0)
        if event["type"] == "price_update":
            price_delta = round(event["price"] - current_price, 2)
        else:
            price_delta = 0.0
        mapping.update(
            {
                "price": event["price"],
                "price_delta": price_delta,
                "avg_rating": float(redis.hget(r_hash, "avg_rating") or event["stars"] or 0.0),
                "stars": float(redis.hget(r_hash, "stars") or event["stars"] or 0.0),
            }
        )
        redis.hset(r_hash, mapping=mapping)
        redis.zadd(price_ranking_key(event), {r_hash: event["price"]})
        redis.zadd(variation_ranking_key(), {r_hash: abs(price_delta)})
        redis.execute_command("GEOADD", station_geo_key(), event["lon"], event["lat"], event["station_num"])
        ensure_ts_add(
            redis,
            ts_key(event),
            event["ts"],
            event["price"],
            {
                "station_id": event["station_num"],
                "fuel_type": event["fuel_type"],
                "metric": "price",
            },
        )
        print(
            f"[REDIS] SET {r_hash} price={event['price']} | "
            f"ranking={price_ranking_key(event)}"
        )

    elif event["type"] == "search":
        redis.zincrby(search_neighborhood_ranking_key(), 1, event["neighborhood"])
        redis.zincrby(search_fuel_ranking_key(), 1, event["fuel_type"])
        print(
            f"[REDIS] SEARCH {event['fuel_type']} | {event['neighborhood']} | {event['search_term']}"
        )

    elif event["type"] == "rating":
        redis.hincrbyfloat(r_hash, "rating_sum", event["stars"])
        redis.hincrby(r_hash, "rating_count", 1)
        rating_sum = float(redis.hget(r_hash, "rating_sum") or 0.0)
        rating_count = int(redis.hget(r_hash, "rating_count") or 1)
        avg = round(rating_sum / max(rating_count, 1), 2)
        redis.hset(r_hash, mapping={"stars": avg, "avg_rating": avg})
        print(f"[REDIS] HSET {r_hash} avg_rating {avg}")


def handle_event(redis: Redis, raw_event: Dict[str, Any]) -> None:
    event = normalize_event(raw_event)
    if event["type"] not in {"station_snapshot", "price_update", "search", "rating"}:
        return

    if event["type"] == "search":
        print(f"[EVENT] search | {event['fuel_type']} | {event['neighborhood']}")
    else:
        print(
            f"[EVENT] {event['type']} | {event['station_id']} | {event['station_name']} | {event['neighborhood']}"
        )
    apply_to_redis(redis, event)


def backfill_existing(col, redis: Redis, limit: int = 50000) -> None:
    processed = 0
    for doc in col.find({}).sort("ts", 1).limit(limit):
        handle_event(redis, doc)
        processed += 1
    print(f"[CONSUMER] Backfill concluído: {processed} eventos.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Consome eventos do MongoDB Change Stream e publica no Redis.")
    parser.add_argument("--skip-backfill", action="store_true", help="Não processa eventos já existentes.")
    args = parser.parse_args()

    mongo = MongoClient(MONGO_URI)
    redis = Redis(host=REDIS_HOST, port=REDIS_PORT, decode_responses=True)
    col = mongo[DB_NAME][COLLECTION_NAME]

    if not args.skip_backfill:
        backfill_existing(col, redis)

    print("[CONSUMER] Conectado ao MongoDB Change Stream")
    print("[CONSUMER] Aguardando eventos...")

    while True:
        try:
            with col.watch([{"$match": {"operationType": "insert"}}], full_document="updateLookup") as stream:
                for change in stream:
                    handle_event(redis, change["fullDocument"])
        except Exception as exc:
            print(f"[CONSUMER] Reconectando após erro: {exc}")
            time.sleep(2)


if __name__ == "__main__":
    main()
