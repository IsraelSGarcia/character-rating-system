import requests
import re
import json
from bs4 import BeautifulSoup

headers = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/*,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

def search_google_images(query):
    print(f"\n=== Google Images for: {query} ===")
    url = "https://www.google.com/search"
    params = {"q": query, "tbm": "isch"}
    r = requests.get(url, params=params, headers=headers, timeout=6)
    print("Status:", r.status_code)
    
    html = r.text
    # Google Images embeds high-res image data in JavaScript variables:
    # Pattern: [0,"https://encrypted-tbn0.gstatic.com/...",height,width]
    # And original URLs: ["https://original-url.jpg", height, width]
    
    # 1. Look for image URLs in script tags or img src
    soup = BeautifulSoup(html, "html.parser")
    img_tags = [img.get("src") for img in soup.find_all("img") if img.get("src") and img.get("src").startswith("http")]
    print(f"Found {len(img_tags)} img tags")
    
    # 2. Extract original image URLs embedded in Google's AF_initDataCallback
    # Format: ["https://...", width, height]
    matches = re.findall(r'\["(https?://[^"]+\.(?:jpg|jpeg|png|webp|avif)[^"]*)",\s*(\d+),\s*(\d+)\]', html, re.IGNORECASE)
    print(f"Found {len(matches)} JSON image tuples:")
    extracted = []
    seen = set()
    for m in matches:
        u = m[0]
        # Clean unicode escapes
        u = u.encode("utf-8").decode("unicode_escape", errors="ignore")
        if u not in seen and not any(bad in u.lower() for bad in ["gstatic.com", "google.com", "logo", "icon"]):
            seen.add(u)
            extracted.append({"url": u, "width": int(m[2]), "height": int(m[1])})
            
    print(f"Extracted {len(extracted)} valid web images from open internet:")
    for ex in extracted[:5]:
        print(f"  [{ex['width']}x{ex['height']}] {ex['url']}")
        
    return extracted

search_google_images("Takuya Yagami Classroom of the Elite")
search_google_images("Black Vanguard Lindamea Black Souls")
