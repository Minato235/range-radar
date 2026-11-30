"""Freeze an outcome-blind historical universe using pinned membership and holdings."""

from collections import Counter
import csv
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path

import requests

from research.fetch_support_bounce import TICKERS


ANCHOR = "2015-12-31"
HOLDINGS = "https://raw.githubusercontent.com/riazarbi/sp500-scraper/f34fbc7102e949d33cecb2f4885f7c5f200e875d/ishares/sp500/csv/20151231.csv"
MEMBERSHIP = "https://raw.githubusercontent.com/lawcal/sp500-components-history/580c2b76e6f0d11db7788f3dae960fd76854d0b3/data/components_history.csv"
UNIVERSE = Path(__file__).with_name("expanded_universe.json")
ALIASES = {"BRKB": "BRK-B", "FB": "META", "PCLN": "BKNG", "CTL": "LUMN"}
MEMBER_ALIASES = {"BRKB": "BRK.B", "BFB": "BF.B"}


def csv_source(url):
    response = requests.get(url, timeout=30)
    response.raise_for_status()
    return list(csv.DictReader(StringIO(response.content.decode("utf-8-sig")))), sha256(response.content).hexdigest()


def select(holdings, membership):
    by_ticker = {
        row["symbol"]: row for row in holdings
        if (row["asset_class"], row["location"], row["market_currency"]) == ("Equity", "United States", "USD")
        and len(row["CUSIP"]) >= 6
    }
    history = {}
    by_cik = {}
    for row in membership:
        history.setdefault(row["symbol"], []).append(row)
        if row["cik"]:
            by_cik.setdefault(row["cik"], []).append(row)
    selected = []
    taken = set()
    slots = Counter()

    def select_ticker(ticker, cohort, removal=None):
        if ticker == "AMD":
            selected.append({
                "symbol": ticker, "vendor_symbol": ticker, "name": "Advanced Micro Devices", "sector": "Information Technology",
                "cohort": cohort, "anchor_weight_pct": None, "anchor_cusip": None, "archived_removed": None,
                "anchor_member_exception": "original study name; archive records re-entry 2017-03-20",
            })
            slots["Information Technology"] += 1
            return
        row = by_ticker[ticker]
        taken.add(row["CUSIP"][:6])
        slots[row["sector"]] += 1
        selected.append({
            "symbol": ticker, "vendor_symbol": ALIASES.get(ticker, ticker), "name": row["name"], "sector": row["sector"],
            "cohort": cohort, "anchor_weight_pct": float(row["weight_pct"]), "anchor_cusip": row["CUSIP"],
            "archived_removed": removal,
        })

    for ticker in TICKERS[:-1]:
        select_ticker(ticker, "original")
    sectors = sorted({row["sector"] for row in by_ticker.values()})
    ordered = sorted(by_ticker, key=lambda ticker: (-float(by_ticker[ticker]["weight_pct"]), ticker))
    candidates = {sector: [ticker for ticker in ordered if by_ticker[ticker]["sector"] == sector] for sector in sectors}

    def next_in_sector(sector):
        return next((ticker for ticker in candidates[sector] if by_ticker[ticker]["CUSIP"][:6] not in taken), None)

    for sector in sectors:
        while slots[sector] < 9 and (ticker := next_in_sector(sector)) is not None:
            select_ticker(ticker, "anchor")
    while len(selected) < 90:
        before = len(selected)
        for sector in sectors:
            ticker = next_in_sector(sector)
            if ticker and len(selected) < 90:
                select_ticker(ticker, "anchor")
        if len(selected) == before:
            raise ValueError("The anchor cannot supply 90 distinct issuers.")

    def archived_removals(ticker):
        rows = history.get(MEMBER_ALIASES.get(ticker, ticker), ())
        for row in rows:
            added, removed, cik = row["date_added"][:10], row["date_removed"][:10], row["cik"]
            if added <= ANCHOR < removed <= "2020-12-31" and cik and not any(
                other is not row and other["date_added"][:10] <= removed
                and (not other["date_removed"] or other["date_removed"][:10] > removed)
                for other in by_cik[cik]
            ):
                yield removed

    removal_pool = sorted(
        (removed, -float(by_ticker[ticker]["weight_pct"]), ticker)
        for ticker in by_ticker for removed in archived_removals(ticker)
    )
    for year in range(2016, 2021):
        count = 0
        for removed, _, ticker in removal_pool:
            if removed[:4] == str(year) and by_ticker[ticker]["CUSIP"][:6] not in taken:
                select_ticker(ticker, "removal", removed)
                count += 1
                if count == 2:
                    break
        if count != 2:
            raise ValueError(f"Expected two distinct archived removals for {year}.")
    for row in selected:
        if row["archived_removed"] is None:
            row["archived_removed"] = next(archived_removals(row["symbol"]), None)
    return selected


def main():
    if UNIVERSE.exists():
        raise SystemExit(f"Universe already frozen at {UNIVERSE}.")
    holdings, holdings_hash = csv_source(HOLDINGS)
    membership, membership_hash = csv_source(MEMBERSHIP)
    selected = select(holdings, membership)
    UNIVERSE.write_text(json.dumps({
        "anchor": ANCHOR, "sources": {HOLDINGS: holdings_hash, MEMBERSHIP: membership_hash},
        "securities": selected,
    }, indent=2) + "\n", encoding="utf-8")
    print(f"Frozen {len(selected)} stocks in {len({row['sector'] for row in selected})} sectors.")


if __name__ == "__main__":
    main()
