#!/usr/bin/env python3
"""Collecte les temps finaux (meilleur tour) par pilote des Essais Libres
d'essais (FP1/FP2/FP3) de la saison de F1 en cours.

Source : API Jolpica F1 (https://api.jolpi.ca), successeur d'Ergast.
Sorties :
  - temps_essais_libres_<annee>.json : données structurées complètes
  - essais_libres_<annee>.csv        : tableau aplati (round, session, pilote, temps)

Usage :
  python3 f1_essais_libres.py            # saison en cours
  python3 f1_essais_libres.py --annee 2025
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import time
import unicodedata
import urllib.error
import urllib.request
from datetime import datetime, timezone

BASE = "https://api.jolpi.ca"
HEADERS = {"User-Agent": "f1-essais-libres/1.0 (collector F1 FP times)"}
PAUSE = 1.5  # secondes entre requêtes pour respecter le rate-limit

EQUIPES_SLUGS = {
    "alpine": "alpine",
    "alpine f1 team": "alpine",
    "aston martin": "astonmartin",
    "aston martin aramco": "astonmartin",
    "aston martin f1 team": "astonmartin",
    "audi": "audi",
    "audi f1 team": "audi",
    "cadillac": "cadillac",
    "cadillac f1 team": "cadillac",
    "ferrari": "ferrari",
    "scuderia ferrari": "ferrari",
    "haas": "haasf1team",
    "haas f1 team": "haasf1team",
    "kick sauber": "kicksauber",
    "mclaren": "mclaren",
    "mercedes": "mercedes",
    "mercedes amg": "mercedes",
    "mercedes amg petronas": "mercedes",
    "rb": "rb",
    "racing bulls": "racingbulls",
    "red bull": "redbullracing",
    "red bull racing": "redbullracing",
    "sauber": "sauber",
    "stake sauber": "sauber",
    "visa cash app racing bulls": "racingbulls",
    "williams": "williams",
    "williams racing": "williams",
}


def get_json(url: str, retries: int = 6) -> dict:
    req = urllib.request.Request(url, headers=HEADERS)
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                time.sleep(PAUSE)
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 429:
                wait = 8 * (attempt + 1)
                print(f"  429 rate-limit, attente {wait}s ...")
                time.sleep(wait)
                continue
            if e.code == 404:
                return {}
            raise
    raise RuntimeError(f"Rate-limit persistant sur {url}")


def normaliser(nom: str) -> str:
    ascii_nom = unicodedata.normalize("NFKD", nom).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", " ", ascii_nom.lower()).strip()


def logo_equipe(nom: str, annee: int) -> str:
    slug = EQUIPES_SLUGS.get(normaliser(nom))
    if not slug:
        return ""
    return (
        f"https://media.formula1.com/image/upload/v1740000001/common/f1/"
        f"{annee}/{slug}/{annee}{slug}logowhite.webp"
    )


def drapeau_url(emoji: str) -> str:
    if len(emoji) != 2 or not all(0x1F1E6 <= ord(c) <= 0x1F1FF for c in emoji):
        return ""
    code = "".join(chr(ord(c) - 0x1F1E6 + ord("a")) for c in emoji)
    return f"https://flagcdn.com/w40/{code}.png"


def saison_en_cours() -> int:
    d = get_json(f"{BASE}/ergast/f1/current.json")
    return int(d["MRData"]["RaceTable"]["season"])


def collecter(annee: int) -> dict:
    sched = get_json(f"{BASE}/f1/alpha/schedules/{annee}/")
    events = sched["data"]["events"]

    out = {
        "source": "Jolpica F1 API",
        "season": annee,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "sessions": [],
    }

    for event in events:
        rnd = event["round"]
        if rnd.get("is_cancelled") or rnd.get("number") is None:
            print(f"Round annulé - {rnd['name']} : ignoré")
            continue
        print(f"Round {rnd['number']:2d} - {rnd['name']}")
        for slot in event["schedule"]:
            code = slot["code"]
            if code not in ("FP1", "FP2", "FP3"):
                continue
            results = get_json(f"{BASE}/f1/alpha/results/{rnd['id']}/{code}/")
            data = results.get("data")
            if not data or not data.get("results"):
                print(f"  {code}: aucune donnée")
                continue
            rows = [
                {
                    "position": r.get("position"),
                    "pilote": f"{r['driver']['given_name']} {r['driver']['family_name']}",
                    "abreviation": r["driver"]["abbreviation"],
                    "equipe": r["team"]["name"],
                    "nationalite": r["driver"].get("nationality", ""),
                    "code_pays": r["driver"].get("country_code", ""),
                    "drapeau": r["driver"].get("country_flag", ""),
                    "drapeau_url": drapeau_url(r["driver"].get("country_flag") or ""),
                    "equipe_logo": logo_equipe(r["team"]["name"], annee),
                    "temps_final": r.get("time"),
                    "tours": r.get("laps"),
                    "round": rnd["number"],
                    "grand_prix": rnd["name"],
                    "session": code,
                    "date": data["timestamp"],
                }
                for r in data["results"]
            ]
            print(f"  {code}: {len(rows)} pilotes, pole {rows[0]['pilote']} {rows[0]['temps_final']}")
            out["sessions"].append(
                {
                    "round": rnd["number"],
                    "grand_prix": rnd["name"],
                    "circuit": data["circuit"]["name"],
                    "session": code,
                    "timestamp": data["timestamp"],
                    "classement": rows,
                }
            )
    return out


def ecrire_csv(out: dict, chemin: str) -> None:
    with open(chemin, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["season", "round", "grand_prix", "session", "position",
                    "pilote", "equipe", "nationalite", "drapeau", "drapeau_url",
                    "equipe_logo", "temps_final", "tours"])
        for s in out["sessions"]:
            for r in s["classement"]:
                w.writerow([out["season"], r["round"], r["grand_prix"], r["session"],
                            r["position"], r["pilote"], r["equipe"], r["nationalite"],
                            r["drapeau"], r["drapeau_url"], r["equipe_logo"],
                            r["temps_final"], r["tours"]])


def main() -> None:
    ap = argparse.ArgumentParser(description="Temps finaux des Essais Libres F1")
    ap.add_argument("--annee", type=int, default=None,
                    help="Saison (défaut : saison en cours)")
    args = ap.parse_args()

    annee = args.annee or saison_en_cours()
    print(f"Saison {annee}\n")

    out = collecter(annee)

    json_path = f"temps_essais_libres_{annee}.json"
    csv_path = f"essais_libres_{annee}.csv"
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    ecrire_csv(out, csv_path)

    n = sum(len(s["classement"]) for s in out["sessions"])
    print(f"\n{len(out['sessions'])} séances, {n} lignes de classement")
    print(f"Écrit : {json_path}")
    print(f"Écrit : {csv_path}")


if __name__ == "__main__":
    main()
