"""Village search with Amazon Location Service (geo-places SearchText)."""

from __future__ import annotations

INDIA_CENTRE = [78.9629, 22.5937]          # lon, lat (Location uses lon/lat order)
INDIA_BOUNDS = {"lat": (6.0, 37.6), "lon": (68.0, 97.5)}
MAX_QUERY_CHARS = 100

_client = None


def _geo():
    global _client
    if _client is None:
        import boto3

        _client = boto3.client("geo-places")
    return _client


def in_india(lat: float, lon: float) -> bool:
    return (
        INDIA_BOUNDS["lat"][0] <= lat <= INDIA_BOUNDS["lat"][1]
        and INDIA_BOUNDS["lon"][0] <= lon <= INDIA_BOUNDS["lon"][1]
    )


def short_name(title: str) -> str:
    """'Mahilpur, Garhshankar, Punjab, India' -> 'Mahilpur'."""
    return (title or "").split(",")[0].strip()[:60]


def search(query: str, max_results: int = 5, geo=None) -> list[dict]:
    query = (query or "").strip()[:MAX_QUERY_CHARS]
    if len(query) < 2:
        return []
    response = (geo or _geo()).search_text(
        QueryText=query,
        BiasPosition=INDIA_CENTRE,
        Filter={"IncludeCountries": ["IND"]},
        MaxResults=max_results,
    )
    results = []
    for item in response.get("ResultItems", []):
        position = item.get("Position")
        if not position or len(position) != 2:
            continue
        lon, lat = position
        if not in_india(lat, lon):
            continue
        title = item.get("Title", "")
        results.append({
            "name": short_name(title),
            "title": title,
            "place_type": item.get("PlaceType", ""),
            "lat": round(lat, 4),
            "lon": round(lon, 4),
        })
    return results
