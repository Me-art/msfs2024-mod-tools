#!/usr/bin/env python3
"""
MSFS 2024 Mod Cleanup
Leest het mod-rapport en toont mods met ontbrekende bestanden.
Je kiest zelf per mod (of allemaal) of je ze verwijdert.

Gebruik:
  1. Zorg dat het laatste rapport op je bureaublad staat
     (msfs2024_mod_rapport.html)
  2. Dubbelklik dit script of draai: python K_msfs2024_cleanup.py
"""

import json
import re
import shutil
import sys
from pathlib import Path
from datetime import datetime

# ── Configuratie ──────────────────────────────────────────────────────────────
# Rapport-pad (zelfde logica als de validator)
RAPPORT = next(
    (Path.home() / d / "msfs2024_mod_rapport.html"
     for d in ("Desktop", "Bureau", "Bureaublad")
     if (Path.home() / d).exists()),
    Path.home() / "msfs2024_mod_rapport.html"
)

# Prullenbak-map — verwijderde mods gaan hier naartoe (NIET permanent gewist)
PRULLENBAK = next(
    (Path.home() / d / "MSFS2024_Cleanup_Prullenbak"
     for d in ("Desktop", "Bureau", "Bureaublad")
     if (Path.home() / d).exists()),
    Path.home() / "MSFS2024_Cleanup_Prullenbak"
)

# ── Mods ophalen uit rapport ───────────────────────────────────────────────────

def lees_kapotte_mods(rapport: Path) -> list:
    """Haalt alle mods met ontbrekende bestanden op uit het HTML-rapport."""
    try:
        content = rapport.read_text(encoding="utf-8")
    except Exception as e:
        print(f"FOUT: rapport niet leesbaar: {e}")
        sys.exit(1)

    cards = re.findall(r'<details class="card[^"]*".*?</details>', content, re.DOTALL)
    mods = []

    for card in cards:
        if "niet gevonden op schijf" not in card:
            continue

        pad_match   = re.search(r'📁 ([^<]+)', card)
        titel_match = re.search(r'class="mod-title">([^<]+)', card)
        aantallen   = re.findall(r'(\d+) bestand\(en\) niet gevonden', card)
        ontbrekend  = sum(int(a) for a in aantallen)

        if not pad_match:
            continue

        mods.append({
            "titel":      titel_match.group(1).strip() if titel_match else "onbekend",
            "pad":        pad_match.group(1).strip(),
            "ontbrekend": ontbrekend,
        })

    # Sorteren: meeste ontbrekende bestanden eerst (waarschijnlijk meest kapot)
    mods.sort(key=lambda m: -m["ontbrekend"])
    return mods


# ── Verwijder naar prullenbak ─────────────────────────────────────────────────

def verplaats_naar_prullenbak(mod_pad: Path) -> bool:
    """
    Verplaatst de mod-map naar de prullenbak op het bureaublad.
    Permanent verwijderen doe je zelf achteraf als alles goed werkt.
    """
    PRULLENBAK.mkdir(exist_ok=True)
    doel = PRULLENBAK / mod_pad.name

    # Als er al een map met die naam in de prullenbak zit, voeg timestamp toe
    if doel.exists():
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        doel = PRULLENBAK / f"{mod_pad.name}_{ts}"

    try:
        shutil.move(str(mod_pad), str(doel))
        return True
    except Exception as e:
        print(f"  FOUT bij verplaatsen: {e}")
        return False


# ── Interactieve menu's ────────────────────────────────────────────────────────

def toon_lijst(mods: list) -> None:
    print(f"\n{'Nr':>3}  {'Ontbrekend':>10}  Mod")
    print("─" * 80)
    for i, m in enumerate(mods, 1):
        titel = m["titel"][:55] + "…" if len(m["titel"]) > 56 else m["titel"]
        print(f"  {i:>2}  {m['ontbrekend']:>8}x    {titel}")
    print("─" * 80)
    print(f"  Totaal: {len(mods)} mods met ontbrekende bestanden\n")


def vraag_keuze(mods: list) -> list:
    """Geeft de lijst van te verwijderen mods terug op basis van gebruikerskeuze."""
    print("Opties:")
    print("  [A]  Alle mods verplaatsen naar prullenbak")
    print("  [N]  Nummers opgeven (bijv: 1 3 5-8)")
    print("  [Q]  Afsluiten zonder iets te doen")
    print()

    while True:
        keuze = input("Keuze: ").strip().upper()

        if keuze == "Q":
            print("Afgebroken.")
            sys.exit(0)

        if keuze == "A":
            return mods

        if keuze == "N":
            nrs_input = input("Nummers (bijv. 1 3 5-8): ").strip()
            geselecteerd = set()
            for deel in nrs_input.split():
                if "-" in deel:
                    try:
                        a, b = deel.split("-")
                        geselecteerd.update(range(int(a), int(b) + 1))
                    except ValueError:
                        pass
                elif deel.isdigit():
                    geselecteerd.add(int(deel))

            geldig = [mods[i - 1] for i in geselecteerd if 1 <= i <= len(mods)]
            if not geldig:
                print("Geen geldige nummers. Probeer opnieuw.")
                continue
            return geldig

        print("Ongeldige keuze. Typ A, N of Q.")


def bevestig(mods: list) -> bool:
    print(f"\nDeze {len(mods)} mod(s) worden naar de prullenbak verplaatst:")
    for m in mods:
        print(f"  • {m['titel']}  ({m['pad']})")
    print(f"\nPrullenbak: {PRULLENBAK}")
    print("Je kunt ze daarna zelf permanent verwijderen als alles goed werkt.\n")
    ant = input("Doorgaan? (ja/nee): ").strip().lower()
    return ant in ("ja", "j", "yes", "y")


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    print("=" * 60)
    print("  MSFS 2024 Mod Cleanup")
    print("=" * 60)

    if not RAPPORT.exists():
        print(f"\nFOUT: rapport niet gevonden:\n  {RAPPORT}")
        print("Voer eerst de validator uit zodat het rapport aanwezig is.")
        input("\nDruk Enter om af te sluiten...")
        sys.exit(1)

    print(f"\nRapport: {RAPPORT}")
    mods = lees_kapotte_mods(RAPPORT)

    if not mods:
        print("\n✓ Geen mods met ontbrekende bestanden gevonden. Alles ziet er goed uit!")
        input("\nDruk Enter om af te sluiten...")
        sys.exit(0)

    toon_lijst(mods)
    te_verwijderen = vraag_keuze(mods)

    if not bevestig(te_verwijderen):
        print("Afgebroken.")
        input("\nDruk Enter om af te sluiten...")
        sys.exit(0)

    # Verplaatsen
    print()
    geslaagd = 0
    mislukt  = 0
    logregels = []

    for m in te_verwijderen:
        mod_pad = Path(m["pad"])
        if not mod_pad.exists():
            print(f"  ⚠ Niet gevonden (al verwijderd?): {mod_pad.name}")
            logregels.append(f"NIET GEVONDEN: {m['pad']}")
            mislukt += 1
            continue

        if verplaats_naar_prullenbak(mod_pad):
            print(f"  ✓ Verplaatst: {m['titel']}")
            logregels.append(f"VERPLAATST: {m['pad']}")
            geslaagd += 1
        else:
            logregels.append(f"MISLUKT: {m['pad']}")
            mislukt += 1

    # Log wegschrijven naast prullenbak
    log_pad = PRULLENBAK / f"cleanup_log_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"
    PRULLENBAK.mkdir(exist_ok=True)
    log_pad.write_text("\n".join(logregels), encoding="utf-8")

    print(f"\n── Klaar ──")
    print(f"  Verplaatst : {geslaagd}")
    print(f"  Mislukt    : {mislukt}")
    print(f"  Log        : {log_pad}")
    print(f"  Prullenbak : {PRULLENBAK}")
    print()
    print("Draai de validator opnieuw na het opruimen voor een bijgewerkt rapport.")
    input("\nDruk Enter om af te sluiten...")


if __name__ == "__main__":
    main()
