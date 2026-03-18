import time
from typing import List, Tuple

from redis import Redis
from redis.commands.search.query import Query


REDIS_HOST = "localhost"
REDIS_PORT = 6379
FUEL_TYPES = ["gasolina_comum", "gasolina_aditivada", "etanol", "diesel_s10", "gnv"]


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


def cheapest_stations(redis: Redis, fuel_type: str, limit: int = 10):
    query = Query(f"@fuel_type:{{{tag_escape(fuel_type)}}}").sort_by("price", asc=True).paging(0, limit)
    return redis.ft("idx:postos").search(query)


def top_neighborhoods(redis: Redis, n: int = 10) -> List[Tuple[str, float]]:
    return redis.zrevrange("ranking:buscas:bairros", 0, n - 1, withscores=True)


def top_fuels(redis: Redis, n: int = 10) -> List[Tuple[str, float]]:
    return redis.zrevrange("ranking:buscas:combustiveis", 0, n - 1, withscores=True)


def top_variations(redis: Redis, n: int = 10) -> List[Tuple[str, float]]:
    return redis.zrevrange("ranking:variacao:preco", 0, n - 1, withscores=True)


def price_series(redis: Redis, station_numeric_id: str, fuel_type: str):
    key = f"ts:posto:{station_numeric_id}:{fuel_type}:price"
    return redis.execute_command("TS.RANGE", key, "-", "+", "AGGREGATION", "last", "60000")


def nearby_stations(redis: Redis, lon: float, lat: float, radius_km: float = 3.0):
    return redis.execute_command(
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


def print_block(title: str) -> None:
    print("\n" + "=" * 80)
    print(title)
    print("=" * 80)


def main() -> None:
    redis = Redis(host=REDIS_HOST, port=REDIS_PORT, decode_responses=True)
    print("[READER] Consultas em tempo real iniciadas.")

    while True:
        print_block("Menores precos por gasolina comum")
        try:
            result = cheapest_stations(redis, "gasolina_comum", 10)
            for doc in result.docs:
                print(
                    f"{doc.id} | {getattr(doc, 'station_name', '-')}"
                    f" | bairro={getattr(doc, 'neighborhood', '-')}"
                    f" | preco={getattr(doc, 'price', '-')}"
                )
        except Exception as exc:
            print(f"Falha na busca por preco: {exc}")

        print_block("Top bairros por buscas")
        for idx, (member, score) in enumerate(top_neighborhoods(redis), start=1):
            print(f"{idx:02d}. {member} -> {int(score)} buscas")

        print_block("Combustiveis mais buscados")
        for idx, (member, score) in enumerate(top_fuels(redis), start=1):
            print(f"{idx:02d}. {member} -> {int(score)} buscas")

        print_block("Maiores variacoes recentes de preco")
        for idx, (member, score) in enumerate(top_variations(redis), start=1):
            print(f"{idx:02d}. {member} -> delta {score:.2f}")

        print_block("Postos proximos de um ponto de referencia")
        try:
            nearby = nearby_stations(redis, -46.6333, -23.5505, 5.0)
            for member, dist in nearby:
                print(f"{member} -> {float(dist):.2f} km")
        except Exception as exc:
            print(f"Falha na busca geoespacial: {exc}")

        print_block("Série temporal de preco do posto 245 com etanol")
        try:
            series = price_series(redis, "245", "etanol")
            if not series:
                print("Sem dados de série temporal para ts:posto:245:etanol:price.")
            else:
                for point in series[-10:]:
                    ts, value = point
                    print(f"{ts} -> {value}")
        except Exception as exc:
            print(f"Falha na TimeSeries: {exc}")

        time.sleep(5)


if __name__ == "__main__":
    main()
