import sys
sys.path.insert(0, ".")

from character_rating.storage.database import Database
from character_rating.storage.image_cache import ImageCache
from character_rating.image_search import find_best_character_image

db = Database("data/characters.db")
cache = ImageCache()

targets = ["char_27_black_vanguard_linda", "char_07_yagami_takuya"]

for cid in targets:
    chars = {c["id"]: c for c in db.get_characters()}
    c = chars.get(cid)
    if not c:
        continue
    name = c["name"]
    series = c.get("attributes", {}).get("Series")
    print(f"\nSearching authentic image for: {name} ({series})")
    best = find_best_character_image(name, series=series)
    print("Found match:", best)
    if best and best.get("url"):
        # Cache image locally
        local_url = cache.cache_image_from_url(cid, best["url"])
        # Update character attribute Image
        db.update_character_attributes(cid, {"Image": best["url"]})
        print(f"Updated {cid} -> {best['url']} (local: {local_url})")

print("\n--- Verifying updated characters in database ---")
for c in db.get_characters():
    if c["id"] in targets:
        print(c["id"], c["name"], c.get("attributes", {}).get("Image"))
