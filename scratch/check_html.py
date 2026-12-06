import urllib.request
import urllib.parse
from bs4 import BeautifulSoup

data = urllib.parse.urlencode({"q": "Lindamea"}).encode("utf-8")
req = urllib.request.Request(
    "https://html.duckduckgo.com/html/",
    data=data,
    headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    }
)
with urllib.request.urlopen(req) as resp:
    html = resp.read().decode("utf-8", errors="ignore")
    soup = BeautifulSoup(html, "html.parser")
    print("Links count:", len(soup.find_all("a")))
    for a in soup.find_all("a"):
        h = a.get("href", "")
        if "http" in h:
            print("  Link:", a.get_text(strip=True)[:40], "->", h[:80])
