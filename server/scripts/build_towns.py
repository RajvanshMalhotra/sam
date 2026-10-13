"""Builds sam/data/towns_in.tsv from GeoNames: every Indian town over 5,000 people, with district and state.

    curl -LO https://download.geonames.org/export/dump/cities5000.zip && unzip cities5000.zip
    curl -LO https://download.geonames.org/export/dump/admin1CodesASCII.txt
    curl -LO https://download.geonames.org/export/dump/admin2Codes.txt
    python scripts/build_towns.py <dir with those files> sam/data/towns_in.tsv

GeoNames data is CC BY 4.0 (https://www.geonames.org); the output's first line says so.
"""
import sys
from pathlib import Path


def names(path: Path, depth: int) -> dict[str, str]:
    """'IN.10' -> 'Haryana' (depth 2) or 'IN.10.072' -> 'Kurukshetra' (depth 3)."""
    out = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        code, _, ascii_name, *_ = line.split("\t")
        if code.startswith("IN.") and code.count(".") == depth - 1:
            out[code] = ascii_name
    return out


def main(src: Path, dest: Path) -> None:
    states = names(src / "admin1CodesASCII.txt", 2)
    districts = names(src / "admin2Codes.txt", 3)
    rows = []
    for line in (src / "cities5000.txt").read_text(encoding="utf-8").splitlines():
        f = line.split("\t")
        if f[8] != "IN":
            continue
        a1, a2 = f"IN.{f[10]}", f"IN.{f[10]}.{f[11]}"
        rows.append((f[2], districts.get(a2, ""), states.get(a1, ""), f[4], f[5], f[14]))
    rows.sort(key=lambda r: -int(r[5]))   # bigger towns first: a tie in distance goes to the better-known one
    with dest.open("w", encoding="utf-8") as out:
        out.write("# Indian towns over 5,000 people. From GeoNames (https://www.geonames.org), CC BY 4.0.\n")
        for r in rows:
            out.write("\t".join(r) + "\n")
    print(f"{len(rows)} towns -> {dest}")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
