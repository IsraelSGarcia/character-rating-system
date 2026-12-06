import requests
import json
import re
from bs4 import BeautifulSoup

headers = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/*,*/*;q=0.8",
}

def inspect_bing_images(query):
    url = f"https://www.bing.com/images/search?q={requests.utils.quote(query)}&first=1"
    r = requests.get(url, headers=headers, timeout=6)
    print(f"\n=== Bing Images for '{query}' [Status {r.status_code}] ===")
    soup = BeautifulSoup(r.text, "html.parser")
    # Bing stores candidate data inside class="iusc" elements with m="{...}"
    items = []
    for a in soup.find_all("a", class_="iusc"):
        m_attr = a.get("m")
        if m_attr:
            try:
                data = json.loads(m_attr)
                img_url = data.get("murl")
                page_url = data.get("purl")
                title = data.get("t") or data.get("desc") or ""
                items.append({
                    "title": title,
                    "img_url": img_url,
                    "page_url": page_url,
                })
            except Exception:
                pass
    print(f"Parsed {len(items)} items with full metadata:")
    for it in items[:6]:
        print("  Title:   ", it["title"])
        print("  Img URL: ", it["img_url"])
        print("  Page URL:", it["page_url"])
    return items

inspect_bing_images("Black Vanguard Lindamea Black Souls")
inspect_bing_images("Takuya Yagami Classroom of the Elite")
