# backend/services/fx_service.py
from pathlib import Path
import json, datetime as dt
import requests
from backend.config import DATA_DIR

CACHE = DATA_DIR / "cache" / "fx_eurjpy.json"
ECB_SERIES = "EXJPUS"   # EUR/JPY via ECB (euro foreign exchange reference rates)
# NB: si tu utilises déjà une autre série, garde-la, l’important est d’avoir 5 ans d’historique.

def fetch_eurjpy_from_ecb():
    """Récupère assez d'historique (≥ 6 ans) pour calculer -5y.

    Essaie plusieurs sources de données dans l'ordre :
    1. Frankfurter.app (simple, basé sur BCE)
    2. Exchange Rate API (gratuit, fiable)
    3. ECB direct (peut être bloqué)
    """
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    end = dt.date.today()
    start = end - dt.timedelta(days=365*6 + 30)  # marge

    history = []
    spot = None

    # Méthode 1: Frankfurter.app - simple et basé sur BCE
    try:
        print("[fx] Trying Frankfurter.app...")
        # Get historical data
        url = f"https://api.frankfurter.app/{start.isoformat()}..{end.isoformat()}?from=EUR&to=JPY"
        r = requests.get(url, timeout=20, headers={"User-Agent": "Mozilla/5.0"})
        r.raise_for_status()
        data = r.json()

        for date_str, rates in data.get("rates", {}).items():
            if "JPY" in rates:
                history.append({"date": date_str, "value": float(rates["JPY"])})

        history.sort(key=lambda x: x["date"])
        spot = history[-1]["value"] if history else None
        print(f"[fx] Frankfurter.app success: {len(history)} days, spot={spot}")
    except Exception as e:
        print(f"[fx] Frankfurter.app failed: {e}")

    # Méthode 2: Exchange Rate API (fallback)
    if not history:
        try:
            print("[fx] Trying Exchange Rate API...")
            # Pour cette API gratuite, on récupère les derniers jours seulement
            for i in range(60):  # derniers 60 jours pour avoir assez de données
                d = end - dt.timedelta(days=i)
                url = f"https://api.exchangerate-api.com/v4/latest/EUR"
                r = requests.get(url, timeout=10)
                r.raise_for_status()
                data = r.json()

                if "rates" in data and "JPY" in data["rates"]:
                    history.append({"date": d.isoformat(), "value": float(data["rates"]["JPY"])})
                    if i == 0:
                        spot = float(data["rates"]["JPY"])
                    break  # Une seule requête suffit pour le spot
            print(f"[fx] Exchange Rate API success: spot={spot}")
        except Exception as e:
            print(f"[fx] Exchange Rate API failed: {e}")

    # Méthode 3: ECB direct (peut être bloqué)
    if not history:
        try:
            print("[fx] Trying ECB direct...")
            url = (
                "https://sdw-wsrest.ecb.europa.eu/service/data/EXR/"
                "D.JPY.EUR.SP00.A"
                f"?startPeriod={start.isoformat()}&endPeriod={end.isoformat()}&format=jsondata"
            )
            r = requests.get(url, timeout=20, headers={"User-Agent": "Mozilla/5.0"})
            r.raise_for_status()
            js = r.json()

            datasets = js["dataSets"][0]["series"]
            serie_key = list(datasets.keys())[0]
            obs = datasets[serie_key]["observations"]
            obs_dim = js["structure"]["dimensions"]["observation"][0]["values"]

            for idx_str, val_arr in obs.items():
                i = int(idx_str)
                date = obs_dim[i]["id"]
                value = float(val_arr[0])
                history.append({"date": date, "value": value})

            history.sort(key=lambda x: x["date"])
            spot = history[-1]["value"] if history else None
            print(f"[fx] ECB direct success: {len(history)} days, spot={spot}")
        except Exception as e:
            print(f"[fx] ECB direct failed: {e}")

    # Si tout échoue, garde l'ancien cache s'il existe
    if not history or not spot:
        print("[fx] All sources failed, keeping old cache if exists")
        if CACHE.exists():
            return _load_cache()
        raise Exception("No FX data source available and no cache exists")

    payload = {"date": end.isoformat(), "spot": spot, "history": history}
    CACHE.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload

def _load_cache():
    if CACHE.exists():
        return json.loads(CACHE.read_text(encoding="utf-8"))
    return {"date": None, "spot": None, "history": []}

def _value_at_or_before(target_iso: str, history: list[dict]):
    """Prend la valeur du jour cible si dispo, sinon la dernière avant (marchés fermés week-end)."""
    # history est triée
    lo, hi = 0, len(history)-1
    ans = None
    while lo <= hi:
        mid = (lo+hi)//2
        d = history[mid]["date"]
        if d == target_iso:
            return history[mid]["value"], d
        if d < target_iso:
            ans = history[mid]
            lo = mid + 1
        else:
            hi = mid - 1
    return (ans["value"], ans["date"]) if ans else (None, None)

def fx_summary_points():
    """Construit le résumé spot + (-7j, -30j, -1y, -5y) avec écarts en %."""
    data = _load_cache()
    spot = data.get("spot")
    hist = data.get("history", [])
    if not spot or not hist:
        return {"spot": spot, "points": []}

    today = dt.date.today()
    targets = [
        ("-7d",  today - dt.timedelta(days=7)),
        ("-30d", today - dt.timedelta(days=30)),
        ("-1y",  today.replace(year=today.year-1)),
        ("-5y",  today.replace(year=today.year-5)),
    ]

    pts = []
    for label, d in targets:
        # gérer 29/02 etc. si année non bissextile
        try:
            t = d
        except ValueError:
            # fallback: 28 février
            t = d.replace(day=28)
        val, date_found = _value_at_or_before(t.isoformat(), hist)
        if val is None:
            pts.append({"label": label, "date": None, "value": None, "diffPct": None, "diffAbs": None})
        else:
            diff_abs = round(spot - val, 4)
            diff_pct = round((spot - val) / val * 100, 3)
            pts.append({
                "label": label,
                "date": date_found,
                "value": round(val, 4),
                "diffAbs": diff_abs,
                "diffPct": diff_pct
            })

    return {"spot": round(spot, 4), "asOf": data.get("date"), "points": pts}
