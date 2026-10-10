import math

LatLng = tuple[float, float]
EARTH_RADIUS_M = 6_371_000.0


def haversine_m(a: LatLng, b: LatLng) -> float:
    lat1, lng1, lat2, lng2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(h))


def decode_polyline(encoded: str) -> list[LatLng]:
    points: list[LatLng] = []
    index, lat, lng = 0, 0, 0
    while index < len(encoded):
        deltas = []
        for _ in range(2):
            shift = result = 0
            while True:
                byte = ord(encoded[index]) - 63
                index += 1
                result |= (byte & 0x1F) << shift
                shift += 5
                if byte < 0x20:
                    break
            deltas.append(~(result >> 1) if result & 1 else result >> 1)
        lat += deltas[0]
        lng += deltas[1]
        points.append((lat / 1e5, lng / 1e5))
    return points


def _encode_value(value: int) -> str:
    value = ~(value << 1) if value < 0 else value << 1
    chars = []
    while value >= 0x20:
        chars.append(chr((0x20 | (value & 0x1F)) + 63))
        value >>= 5
    chars.append(chr(value + 63))
    return "".join(chars)


def encode_polyline(points: list[LatLng]) -> str:
    out, prev_lat, prev_lng = [], 0, 0
    for lat, lng in points:
        ilat, ilng = round(lat * 1e5), round(lng * 1e5)
        out.append(_encode_value(ilat - prev_lat))
        out.append(_encode_value(ilng - prev_lng))
        prev_lat, prev_lng = ilat, ilng
    return "".join(out)


def cumulative_m(points: list[LatLng]) -> list[float]:
    cum = [0.0]
    for a, b in zip(points, points[1:]):
        cum.append(cum[-1] + haversine_m(a, b))
    return cum


def nearest_index(points: list[LatLng], p: LatLng) -> int:
    return min(range(len(points)), key=lambda i: haversine_m(points[i], p))


def slice_ahead(points: list[LatLng], cum: list[float], start_idx: int, length_m: float) -> list[LatLng]:
    end = start_idx
    while end < len(points) - 1 and cum[end] - cum[start_idx] < length_m:
        end += 1
    return points[start_idx:end + 1]


def distance_along_m(points: list[LatLng], cum: list[float], from_idx: int, target: LatLng) -> float:
    return cum[nearest_index(points, target)] - cum[from_idx]
