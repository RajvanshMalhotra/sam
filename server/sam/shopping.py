"""A shopping list kept while they drive ("doodh aur bread mangwana hai", "aur Maggi bhi"), for when they're parked.

Blinkit and Zepto take no orders from other apps, so nothing is ordered here: the phone shows the list in a
notification, and each item opens in Blinkit's or Zepto's search with one tap. One file per account in var/.
"""
import hashlib
import json
import re
from pathlib import Path

MAX_ITEMS = 30
# "2 litre doodh" and "doodh" are the same thing on the list: the newer amount wins
_AMOUNT = re.compile(r"(?i)\d+([.,]\d+)?|\b(kg|kilo|gm|g|grams?|ml|l|litres?|liters?|packets?|packs?|dozen|bottles?|"
                     r"pieces?|pcs|ka|ki|ke|wala|wali|wale)\b|[^\w\s]")


def same_thing(item: str) -> str:
    return " ".join(_AMOUNT.sub(" ", item.casefold()).split())


class ShoppingLists:
    def __init__(self, folder: Path):
        self._folder = Path(folder)

    def _file(self, user_id: str) -> Path:        # hashed: a user id never reaches outside the folder
        return self._folder / (hashlib.sha256(user_id.encode()).hexdigest()[:32] + ".json")

    def get(self, user_id: str) -> list[str]:
        try:
            items = json.loads(self._file(user_id).read_text())
        except (OSError, ValueError):
            return []
        return [str(i) for i in items][:MAX_ITEMS] if isinstance(items, list) else []

    def _put(self, user_id: str, items: list[str]) -> list[str]:
        self._folder.mkdir(parents=True, exist_ok=True)
        self._file(user_id).write_text(json.dumps(items[:MAX_ITEMS], ensure_ascii=False))
        return items[:MAX_ITEMS]

    def add(self, user_id: str, items: list[str]) -> list[str]:
        now = self.get(user_id)
        for item in (" ".join(str(i).split())[:60] for i in items):
            if not same_thing(item):
                continue
            now = [i for i in now if same_thing(i) != same_thing(item)] + [item]
        return self._put(user_id, now)

    def remove(self, user_id: str, items: list[str]) -> list[str]:
        gone = {same_thing(str(i)) for i in items} - {""}
        return self._put(user_id, [i for i in self.get(user_id) if same_thing(i) not in gone])

    def clear(self, user_id: str) -> list[str]:
        return self._put(user_id, [])
