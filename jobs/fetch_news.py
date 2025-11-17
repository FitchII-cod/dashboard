# jobs/fetch_news.py
from pathlib import Path
import json, sys, datetime as dt
from zoneinfo import ZoneInfo
import urllib.request
import xml.etree.ElementTree as ET

# ==== chemins portables (Windows & Linux) ====
BASE_DIR = Path(__file__).resolve().parents[1]        # racine du projet
NEWS_DIR = BASE_DIR / "data" / "news"
NEWS_DIR.mkdir(parents=True, exist_ok=True)

# ==== date du jour en Europe/Paris ====
TZ = ZoneInfo("Europe/Paris")
today = dt.datetime.now(TZ).date()
fname = NEWS_DIR / f"{today.isoformat()}.json"

def save_payload(payload: dict):
    fname.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[news] wrote {fname}")

def try_rss(url: str):
    """Parse RSS feed using standard library XML parser (no external dependencies)."""
    print(f"[news] fetching RSS: {url}")
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req, timeout=10) as response:
            xml_data = response.read()

        # Parse XML
        root = ET.fromstring(xml_data)

        # Find first item (RSS 2.0 format)
        item = root.find('.//item')
        if item is None:
            # Try Atom format
            item = root.find('.//{http://www.w3.org/2005/Atom}entry')
            if item is None:
                print("[news] No items found in RSS feed", file=sys.stderr)
                return None

            # Atom format
            title_elem = item.find('{http://www.w3.org/2005/Atom}title')
            link_elem = item.find('{http://www.w3.org/2005/Atom}link')
            summary_elem = item.find('{http://www.w3.org/2005/Atom}summary')
            content_elem = item.find('{http://www.w3.org/2005/Atom}content')

            title = title_elem.text if title_elem is not None else "—"
            link = link_elem.get('href', '') if link_elem is not None else ""
            lead = summary_elem.text if summary_elem is not None else ""
            body_html = content_elem.text if content_elem is not None else lead
        else:
            # RSS 2.0 format
            title_elem = item.find('title')
            link_elem = item.find('link')
            description_elem = item.find('description')
            content_elem = item.find('{http://purl.org/rss/1.0/modules/content/}encoded')

            title = title_elem.text if title_elem is not None else "—"
            link = link_elem.text if link_elem is not None else ""
            lead = description_elem.text if description_elem is not None else ""
            body_html = content_elem.text if content_elem is not None else lead

        lead = (lead or "").strip()
        if not body_html:
            body_html = f"<p>{lead}</p>" if lead else "<p>—</p>"

        return {
            "title": title,
            "lead": lead,
            "html": body_html,
            "url": link
        }
    except Exception as e:
        print(f"[news] RSS fetch/parse error: {e}", file=sys.stderr)
        return None

def main():
    # 1) Essaye un flux RSS japonais “général”
    sources = [
        "https://www3.nhk.or.jp/rss/news/cat0.xml",        # NHK RSS général
        "https://www3.nhk.or.jp/rss/news/cat5.xml",        # économie
        "https://feeds.bbci.co.uk/japanese/rss.xml"        # BBC Japanese (ex)
    ]

    for src in sources:
        try:
            payload = try_rss(src)
            if payload:
                save_payload(payload)
                return
        except Exception as ex:
            print(f"[news] RSS fetch failed: {ex}", file=sys.stderr)

    # 2) (Option) exemple JSON NHK Easy plus tard (commenté par défaut)
    # try:
    #     print("[news] trying NHK Easy JSON list")
    #     with urllib.request.urlopen("https://www3.nhk.or.jp/news/easy/news-list.json", timeout=10) as resp:
    #         data = json.loads(resp.read().decode("utf-8"))
    #         # data est un dict { "YYYY-MM-DD": [ { "news_id": "...", "title": "...", ...}, ... ] }
    #         # on prend le premier titre du jour s'il existe
    #         arr = data.get(today.isoformat(), [])
    #         if arr:
    #             t = arr[0]
    #             payload = {
    #                 "title": t.get("title", "—"),
    #                 "lead": "",
    #                 "html": "<p>本文は個別ニュースのHTML取得が必要です（未実装）。</p>",
    #                 "url": f"https://www3.nhk.or.jp/news/easy/{t.get('news_id')}/{t.get('news_id')}.html"
    #             }
    #             save_payload(payload)
    #             return
    # except Exception as ex:
    #     print(f"[news] NHK Easy JSON failed: {ex}", file=sys.stderr)

    # 3) Si tout échoue, on écrit un placeholder propre
    print("[news] all sources failed; writing placeholder", file=sys.stderr)
    save_payload({
        "title": "—",
        "lead": "",
        "html": "<p>きょうのニュースはありません。</p>",
        "url": ""
    })

if __name__ == "__main__":
    main()
