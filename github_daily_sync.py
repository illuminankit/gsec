"""
===============================================================================
FREE DAILY NSE G-SEC BHAVCOPY BACKEND (GITHUB ACTIONS — ZERO SERVER / NO CARD)
===============================================================================
Why use this option?
  If NSE ever blocks shared cloud IPs or you want an automatic daily 6:15 PM IST
  JSON feed with zero rate limits, put this script in a free public GitHub repo
  with a 15-line GitHub Actions workflow (.github/workflows/daily_sync.yml).

  It automatically:
    1. Downloads the latest NSE UDiFF CM Bhavcopy .csv.zip (skips holidays)
    2. Extracts every Government Security (GS, SG, TB, GC, GB / SGB)
    3. Saves a compact, CORS-friendly `data/latest_gsecs.json` directly in GitHub
    4. Your frontend reads:
       https://raw.githubusercontent.com/<USER>/<REPO>/main/data/latest_gsecs.json

No third-party Python libraries required (100% Python Standard Library)!
===============================================================================
"""

import csv
import io
import json
import os
import urllib.request
import urllib.error
import zipfile
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
GOVT_SERIES = {"GS", "SG", "TB", "GC", "GB"}

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Referer": "https://www.nseindia.com/all-reports",
    "Accept": "*/*",
}


def download_latest_bhavcopy(lookback_days: int = 8):
    """Walk backwards from today (IST) until an NSE UDiFF Bhavcopy ZIP is found."""
    today_ist = datetime.now(IST).date()

    for offset in range(lookback_days):
        probe_date = today_ist - timedelta(days=offset)
        # Skip Saturday (5) and Sunday (6)
        if probe_date.weekday() >= 5:
            continue

        ymd = probe_date.strftime("%Y-%m-%d")
        compact = probe_date.strftime("%Y%m%d")
        url = (
            f"https://nsearchives.nseindia.com/content/cm/"
            f"BhavCopy_NSE_CM_0_0_0_{compact}_F_0000.csv.zip"
        )
        print(f"Trying {ymd}: {url}")

        req = urllib.request.Request(url, headers=HEADERS)
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                raw_bytes = resp.read()
                # Confirm ZIP magic header ('PK')
                if len(raw_bytes) > 500 and raw_bytes[:2] == b"PK":
                    print(f"Successfully downloaded Bhavcopy for {ymd} ({len(raw_bytes):,} bytes)")
                    return ymd, raw_bytes
        except urllib.error.HTTPError as exc:
            print(f"  HTTP {exc.code} for {ymd} (holiday or not yet published)")
        except Exception as exc:
            print(f"  Error for {ymd}: {exc}")

    raise RuntimeError("Could not find a published NSE Bhavcopy within the lookback window.")


def extract_govt_securities(zip_bytes: bytes):
    """Unzip Bhavcopy in memory and filter all Indian Government Securities."""
    securities = []
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        csv_names = [n for n in zf.namelist() if n.lower().endswith(".csv")]
        if not csv_names:
            raise ValueError("No CSV found inside NSE Bhavcopy ZIP.")

        with zf.open(csv_names[0]) as f:
            text_stream = io.TextIOWrapper(f, encoding="utf-8-sig", errors="replace")
            reader = csv.DictReader(text_stream)

            for row in reader:
                # Support both UDiFF headers and legacy headers
                norm = {k.strip().upper(): (v or "").strip() for k, v in row.items() if k}
                symbol = norm.get("TCKRSYMB") or norm.get("SYMBOL") or ""
                series = norm.get("SCTYSRS") or norm.get("SERIES") or ""
                isin = norm.get("ISIN") or ""
                name = norm.get("FININSTRMNM") or norm.get("DESCRIPTION") or ""
                close_raw = norm.get("CLSPRIC") or norm.get("CLOSE") or norm.get("LASTPRIC") or ""
                val_raw = norm.get("TTLTRFVAL") or norm.get("TOTTRDVAL") or "0"

                is_govt = (
                    series in GOVT_SERIES
                    or symbol.startswith("SGB")
                    or isin.startswith("IN00")
                )
                if not is_govt:
                    continue

                try:
                    close_price = float(close_raw.replace(",", ""))
                    turnover_rs = float(val_raw.replace(",", "")) if val_raw else 0.0
                except ValueError:
                    continue

                if close_price <= 0:
                    continue

                securities.append({
                    "symbol": symbol,
                    "series": series,
                    "isin": isin,
                    "name": name,
                    "nseDirty": round(close_price, 4),
                    "turnoverRs": round(turnover_rs, 2),
                    "turnoverCr": round(turnover_rs / 1e7, 2),
                })

    return securities


def main():
    trade_date, zip_bytes = download_latest_bhavcopy()
    securities = extract_govt_securities(zip_bytes)

    os.makedirs("data", exist_ok=True)
    out_path = os.path.join("data", "latest_gsecs.json")

    payload = {
        "tradeDate": trade_date,
        "generatedAtUtc": datetime.now(timezone.utc).isoformat(),
        "count": len(securities),
        "securities": securities,
    }

    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2)

    print(f"Saved {len(securities)} Government Securities to {out_path}")


if __name__ == "__main__":
    main()
