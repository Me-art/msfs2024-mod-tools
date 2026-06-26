#!/usr/bin/env python3
"""
MSFS 2024 Mod Validator
Zoekt recursief naar mods in je mapstructuur en valideert ze.
Genereert een HTML-rapport op je bureaublad.

Wijzigingen t.o.v. vorige versie:
  - Symlinks worden overgeslagen (GSX/FSDT installeert via Addon Manager + symlink)
  - valideer_manifest() en valideer_layout() geven altijd een tuple terug (bugfix)
  - VALID_CONTENT_TYPES uitgebreid met MSFS 2024 content types (helicopter, glider, etc.)
  - AUTO_FIX modus: veilige manifest-fixes met .bak backup (zie configuratie hieronder)
"""

import json
import os
import sys
import re
import hashlib
from pathlib import Path
from datetime import datetime

# ── Configuratie ──────────────────────────────────────────────────────────────
ROOT = Path(r"G:\MSFS_Addons_2024")
RAPPORT = next(
    (Path.home() / d / "msfs2024_mod_rapport.html"
     for d in ("Desktop", "Bureau", "Bureaublad")
     if (Path.home() / d).exists()),
    Path.home() / "msfs2024_mod_rapport.html"  # fallback: home-map
)

SEMVER = re.compile(r"^\d+\.\d+\.\d+$")
VALID_CONTENT_TYPES = {
    "scenery", "aircraft", "mission", "livery",
    "utility", "simobject", "effects", "sound",
    # MSFS 2024 / GSX extra types
    "airliner", "helicopter", "glider", "balloon",
    "groundvehicle", "animatedobject", "other"
}

# ── Auto-fix configuratie ─────────────────────────────────────────────────────
# Zet op True om veilige fixes automatisch toe te passen.
# Van elk gewijzigd bestand wordt eerst een .bak gemaakt.
AUTO_FIX = True

# Zet op True om ontbrekende md5/size in layout.json te berekenen en in te vullen.
# Eerste run is zwaar (alle bestanden worden gehasht). Volgende runs gebruiken de cache.
FIX_MD5 = True

# Cache-bestand naast het rapport — slaat md5+size per bestand op (pad → {md5, size, mtime})
CACHE_PAD = RAPPORT.parent / "msfs2024_md5cache.json"

# Mapping van bekende niet-standaard content_types naar de MSFS-standaard equivalent.
# Wordt gebruikt om MISC/UNKNOWN/etc. te normaliseren in het rapport (NIET automatisch
# herschreven — content_type is te risicovol om blind te overschrijven).
CONTENT_TYPE_ALIASES = {
    "misc":    "utility",
    "unknown": "utility",
    "weather": "scenery",
    "core":    "utility",
}

# ── Validatie ─────────────────────────────────────────────────────────────────

def auto_fix_manifest(pad: Path, data: dict, mod_dir: Path) -> list:
    """
    Past veilige fixes toe op manifest.json.
    Maakt altijd eerst een .bak voordat er iets wordt geschreven.
    Geeft een lijst terug van toegepaste fixes (voor weergave in rapport).
    """
    fixes = []
    gewijzigd = dict(data)  # werk op kopie

    # Fix 1: minimum_compatibility_version ontbreekt → zelfde waarde als minimum_game_version
    if not gewijzigd.get("minimum_compatibility_version"):
        mgv = gewijzigd.get("minimum_game_version", "1.0.0")
        gewijzigd["minimum_compatibility_version"] = mgv
        fixes.append(f'minimum_compatibility_version toegevoegd: "{mgv}"')

    # Fix 2: package_order_hint ontbreekt bij scenery
    ct = gewijzigd.get("content_type", "").lower()
    if ct == "scenery" and not gewijzigd.get("package_order_hint"):
        gewijzigd["package_order_hint"] = "CUSTOM_WORLD_SCENERY"
        fixes.append('package_order_hint toegevoegd: "CUSTOM_WORLD_SCENERY"')

    # Fix 3: title ontbreekt → mapnaam gebruiken
    if not gewijzigd.get("title"):
        gewijzigd["title"] = mod_dir.name
        fixes.append(f'title toegevoegd: "{mod_dir.name}"')

    # Fix 4: creator ontbreekt → "onbekend"
    if not gewijzigd.get("creator"):
        gewijzigd["creator"] = "onbekend"
        fixes.append('creator toegevoegd: "onbekend"')

    # Fix 5: package_version niet semver maar herstelbaar (bijv. "1" → "1.0.0")
    pv = gewijzigd.get("package_version", "")
    if pv and not SEMVER.match(pv):
        delen = pv.split(".")
        genormaliseerd = ".".join((delen + ["0", "0"])[:3])
        if re.match(r"^\d+\.\d+\.\d+$", genormaliseerd):
            gewijzigd["package_version"] = genormaliseerd
            fixes.append(f'package_version genormaliseerd: "{pv}" → "{genormaliseerd}"')

    if not fixes:
        return []

    # Backup maken vóór schrijven
    bak_pad = pad.with_suffix(".json.bak")
    try:
        bak_pad.write_bytes(pad.read_bytes())
    except Exception as e:
        return [f"⚠ Backup mislukt, fix overgeslagen: {e}"]

    # Gefixte versie wegschrijven (mooi geformatteerd, UTF-8)
    try:
        pad.write_text(json.dumps(gewijzigd, indent=2, ensure_ascii=False), encoding="utf-8")
    except Exception as e:
        # Backup terugzetten bij schrijffout
        try:
            pad.write_bytes(bak_pad.read_bytes())
        except Exception:
            pass
        return [f"⚠ Schrijven mislukt, origineel hersteld: {e}"]

    return fixes


def valideer_manifest(pad: Path, ms20_24: bool) -> list:
    issues = []
    try:
        data = json.loads(pad.read_text(encoding="utf-8"))
    except Exception as e:
        return [{"sev": "error", "cat": "Manifest", "msg": f"Kan manifest.json niet lezen: {e}"}], {}

    pv = data.get("package_version", "")
    if not pv:
        issues.append({"sev": "error", "cat": "Manifest", "msg": '"package_version" ontbreekt'})
    elif not SEMVER.match(pv):
        issues.append({"sev": "warn", "cat": "Manifest", "msg": f'"package_version" geen semver: "{pv}"'})

    mgv = data.get("minimum_game_version", "")
    if not mgv:
        issues.append({"sev": "error", "cat": "Manifest", "msg": '"minimum_game_version" ontbreekt'})
    else:
        major = int(mgv.split(".")[0]) if mgv.split(".")[0].isdigit() else 0
        if major < 1:
            if ms20_24:
                issues.append({"sev": "warn", "cat": "Manifest",
                                "msg": f'"minimum_game_version" is "{mgv}" — MS20-24 compatibele mod, controleer of hij echt werkt in 2024'})
            else:
                issues.append({"sev": "error", "cat": "Manifest",
                                "msg": f'"minimum_game_version" is "{mgv}" — moet ≥1.0.0 zijn voor MSFS 2024'})

    ct = data.get("content_type", "")
    if not ct:
        issues.append({"sev": "error", "cat": "Manifest", "msg": '"content_type" ontbreekt'})
    elif ct.lower() not in VALID_CONTENT_TYPES:
        issues.append({"sev": "warn", "cat": "Manifest", "msg": f'Onbekend content_type: "{ct}"'})

    if not data.get("title"):
        issues.append({"sev": "warn", "cat": "Manifest", "msg": '"title" ontbreekt'})
    if not data.get("creator"):
        issues.append({"sev": "warn", "cat": "Manifest", "msg": '"creator" ontbreekt'})

    # ── Nieuwe SDK checks (v1.6.25+) ──────────────────────────────────────────

    # 1. minimum_compatibility_version aanwezig in mods gebouwd met nieuwere SDK
    if not data.get("minimum_compatibility_version"):
        issues.append({"sev": "warn", "cat": "SDK",
                       "msg": '"minimum_compatibility_version" ontbreekt — mod gebouwd met oude SDK (voor v1.6.25), mogelijk compatibiliteitsproblemen'})

    # 2. minimum_game_version exact 1.0.0 bij pure MS24 mod is verdacht
    if mgv and not ms20_24:
        parts = mgv.split(".")
        major = int(parts[0]) if parts[0].isdigit() else 0
        minor = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 0
        if major == 1 and minor == 0:
            issues.append({"sev": "warn", "cat": "Manifest",
                           "msg": f'"minimum_game_version" is "{mgv}" — absolute minimum, waarschijnlijk vroege port; controleer of de mod recent bijgewerkt is'})

    # 3. package_order_hint ontbreekt bij scenery-mods
    if ct.lower() == "scenery" and not data.get("package_order_hint"):
        issues.append({"sev": "warn", "cat": "Scenery",
                       "msg": '"package_order_hint" ontbreekt — aanbevolen voor scenery (bijv. "CUSTOM_WORLD_SCENERY"); kan laadvolgordeproblemen geven'})

    return issues, data


def laad_cache() -> dict:
    """Laadt de MD5-cache van schijf. Geeft lege dict bij eerste run of fout."""
    try:
        return json.loads(CACHE_PAD.read_text(encoding="utf-8"))
    except Exception:
        return {}


def sla_cache_op(cache: dict) -> None:
    """Schrijft de MD5-cache terug naar schijf."""
    try:
        CACHE_PAD.write_text(json.dumps(cache, indent=2, ensure_ascii=False), encoding="utf-8")
    except Exception as e:
        print(f"  ⚠ Cache opslaan mislukt: {e}")


def bereken_md5(pad: Path, cache: dict) -> tuple[str, int]:
    """
    Berekent MD5 en bestandsgrootte van een bestand.
    Gebruikt cache als het bestand niet gewijzigd is (op basis van mtime).
    Geeft (md5_hex, size_bytes) terug.
    """
    sleutel = str(pad)
    try:
        mtime = pad.stat().st_mtime
    except Exception:
        return "", 0

    cached = cache.get(sleutel)
    if cached and cached.get("mtime") == mtime:
        return cached["md5"], cached["size"]

    # Niet in cache of gewijzigd → hashen
    hasher = hashlib.md5()
    size = 0
    try:
        with open(pad, "rb") as f:
            for blok in iter(lambda: f.read(65536), b""):
                hasher.update(blok)
                size += len(blok)
        md5 = hasher.hexdigest()
        cache[sleutel] = {"md5": md5, "size": size, "mtime": mtime}
        return md5, size
    except Exception:
        return "", 0


def voortgang(huidig: int, totaal: int, naam: str, breedte: int = 40) -> None:
    """Toont een voortgangsbalk in de console (overschrijft de huidige regel)."""
    gevuld = int(breedte * huidig / totaal) if totaal else 0
    balk = "█" * gevuld + "░" * (breedte - gevuld)
    naam_kort = naam[:35] + "…" if len(naam) > 36 else naam.ljust(36)
    print(f"\r  [{balk}] {huidig}/{totaal}  {naam_kort}", end="", flush=True)


def auto_fix_layout(pad: Path, mod_dir: Path, cache: dict) -> list:
    """
    Berekent ontbrekende md5 en size waarden in layout.json.
    Slaat alleen op als er daadwerkelijk iets ontbreekt.
    Maakt eerst een .bak van layout.json.
    Bestanden die niet op schijf staan worden gerapporteerd maar niet verwijderd.
    """
    fixes = []
    try:
        data = json.loads(pad.read_text(encoding="utf-8"))
    except Exception as e:
        return [f"⚠ layout.json lezen mislukt: {e}"]

    content = data.get("content")
    if not isinstance(content, list):
        return []

    gewijzigd = False
    ontbrekend = []

    for entry in content:
        rel_pad = entry.get("path", "")
        if not rel_pad:
            continue

        # layout.json gebruikt forward slashes; normaliseer naar OS-pad
        bestand = mod_dir / Path(rel_pad.replace("\\", "/"))

        if not bestand.exists():
            ontbrekend.append(rel_pad)
            continue

        md5_nodig  = not entry.get("md5")
        size_nodig = entry.get("size") is None

        if md5_nodig or size_nodig:
            md5, size = bereken_md5(bestand, cache)
            if md5:
                if md5_nodig:
                    entry["md5"] = md5
                    gewijzigd = True
                if size_nodig:
                    entry["size"] = size
                    gewijzigd = True

    if ontbrekend:
        fixes.append(f"⚠ {len(ontbrekend)} bestand(en) niet gevonden op schijf — handmatige controle vereist")

    if not gewijzigd:
        return fixes  # niets te schrijven

    # Backup vóór schrijven
    bak_pad = pad.with_suffix(".json.bak")
    try:
        bak_pad.write_bytes(pad.read_bytes())
    except Exception as e:
        return fixes + [f"⚠ Backup layout.json mislukt, fix overgeslagen: {e}"]

    try:
        pad.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        fixes.append("md5/size berekend en ingevuld in layout.json (backup: layout.json.bak)")
    except Exception as e:
        try:
            pad.write_bytes(bak_pad.read_bytes())
        except Exception:
            pass
        fixes.append(f"⚠ Schrijven layout.json mislukt, origineel hersteld: {e}")

    return fixes


def valideer_layout(pad: Path) -> list:
    issues = []
    try:
        data = json.loads(pad.read_text(encoding="utf-8"))
    except Exception as e:
        return [{"sev": "error", "cat": "Layout", "msg": f"Kan layout.json niet lezen: {e}"}], None

    content = data.get("content")
    if not isinstance(content, list):
        return [{"sev": "error", "cat": "Layout", "msg": '"content" array ontbreekt — mod wordt genegeerd of veroorzaakt CTD'}], data

    if len(content) == 0:
        issues.append({"sev": "warn", "cat": "Layout", "msg": '"content" array is leeg'})
        return issues, data

    mp = sum(1 for e in content if not e.get("path"))
    ms = sum(1 for e in content if e.get("size") is None)
    mm = sum(1 for e in content if not e.get("md5"))

    if mp: issues.append({"sev": "error", "cat": "Layout", "msg": f"{mp} entries zonder 'path' veld"})
    if ms: issues.append({"sev": "warn",  "cat": "Layout", "msg": f"{ms} entries zonder 'size'"})
    if mm: issues.append({"sev": "warn",  "cat": "Layout", "msg": f"{mm} entries zonder 'md5' checksum — MSFS 2024 is hier strenger dan 2020"})

    return issues, data


def scan_mods(root: Path) -> list:
    results = []
    print(f"Scannen: {root}")

    # Verzamel eerst alle manifest-paden voor de voortgangsbalk
    alle_manifests = sorted(root.rglob("manifest.json"))
    totaal = len(alle_manifests)

    # MD5-cache laden (eenmalig voor alle mods)
    cache = laad_cache() if FIX_MD5 else {}

    for idx, mf_pad in enumerate(alle_manifests):
        mod_dir = mf_pad.parent

        # Sla symlinks over — FSDT/GSX installeert via Addon Manager + symlink naar Community.
        try:
            if mf_pad.is_symlink() or mod_dir.is_symlink():
                continue
            if any(p.is_symlink() for p in mf_pad.relative_to(root).parents if str(p) != "."):
                continue
        except Exception:
            pass

        # Voortgangsbalk (alleen bij FIX_MD5, anders te snel om nuttig te zijn)
        if FIX_MD5:
            voortgang(idx + 1, totaal, mod_dir.name)

        rel = mod_dir.relative_to(root)
        delen = rel.parts
        ms20_24 = any(p.upper() in ("MS20-24", "MS20_24") for p in delen)

        ly_pad = mod_dir / "layout.json"
        issues = []
        fixes = []
        mf_data = {}
        ly_entry_count = "—"

        # Manifest valideren
        result = valideer_manifest(mf_pad, ms20_24)
        if isinstance(result, tuple):
            mf_issues, mf_data = result
        else:
            mf_issues, mf_data = result, {}
        issues.extend(mf_issues)

        # Auto-fix manifest
        if AUTO_FIX and mf_data:
            mf_fixes = auto_fix_manifest(mf_pad, mf_data, mod_dir)
            fixes.extend(mf_fixes)
            if mf_fixes:
                try:
                    mf_data = json.loads(mf_pad.read_text(encoding="utf-8"))
                    herval_issues, mf_data = valideer_manifest(mf_pad, ms20_24)
                    issues = list(herval_issues)
                except Exception:
                    pass

        # Layout valideren
        if ly_pad.exists():
            # MD5-fix vóór validatie zodat rapport de werkelijke resterende issues toont
            if FIX_MD5:
                ly_fixes = auto_fix_layout(ly_pad, mod_dir, cache)
                fixes.extend(ly_fixes)

            ly_result = valideer_layout(ly_pad)
            if isinstance(ly_result, tuple):
                ly_issues, ly_data = ly_result
            else:
                ly_issues, ly_data = ly_result, None
            issues.extend(ly_issues)
            if ly_data and isinstance(ly_data.get("content"), list):
                ly_entry_count = len(ly_data["content"])
        else:
            issues.append({"sev": "error", "cat": "Structuur",
                           "msg": "layout.json ontbreekt — mod wordt genegeerd of veroorzaakt CTD"})

        errs  = sum(1 for i in issues if i["sev"] == "error")
        warns = sum(1 for i in issues if i["sev"] == "warn")
        status = "error" if errs else "warn" if warns else "ok"

        categorie = " › ".join(delen[:-1]) if len(delen) > 1 else "—"

        results.append({
            "status":        status,
            "title":         mf_data.get("title") or mod_dir.name,
            "creator":       mf_data.get("creator") or "onbekend",
            "content_type":  mf_data.get("content_type") or "—",
            "pkg_ver":       mf_data.get("package_version") or "—",
            "min_ver":       mf_data.get("minimum_game_version") or "—",
            "compat_ver":    mf_data.get("minimum_compatibility_version") or "ontbreekt",
            "order_hint":    mf_data.get("package_order_hint") or "—",
            "folder_name":   mod_dir.name,
            "full_path":     str(mod_dir),
            "categorie":     categorie,
            "ms20_24":       ms20_24,
            "entry_count":   ly_entry_count,
            "issues":        issues,
            "fixes":         fixes,
        })

    # Voortgangsbalk afsluiten met newline
    if FIX_MD5:
        print()

    # Cache opslaan na verwerking van alle mods
    if FIX_MD5:
        sla_cache_op(cache)
        print(f"  Cache opgeslagen: {CACHE_PAD}")

    results.sort(key=lambda r: ({"error": 0, "warn": 1, "ok": 2}[r["status"]], r["title"].lower()))
    return results


# ── HTML rapport ──────────────────────────────────────────────────────────────

def html_badge(status):
    if status == "ok":   return '<span class="badge ok">OK</span>'
    if status == "warn": return '<span class="badge warn">Waarschuwing</span>'
    return '<span class="badge err">Fout</span>'

def html_issues(issues):
    if not issues:
        return '<div class="issue ok-row"><span class="dot ok">✓</span> Alle checks geslaagd</div>'
    rows = []
    for i in issues:
        cls = "err-row" if i["sev"] == "error" else "warn-row"
        dot = "✗" if i["sev"] == "error" else "⚠"
        dotcls = "err" if i["sev"] == "error" else "warn"
        rows.append(f'<div class="issue {cls}"><span class="dot {dotcls}">{dot}</span> {i["msg"]} <span class="cat">[{i["cat"]}]</span></div>')
    return "\n".join(rows)

def html_fixes(fixes: list) -> str:
    if not fixes:
        return ""
    rows = ["".join([
        f'<div class="issue fix-row"><span class="dot fix">✔</span> {f} <span class="cat">[Auto-fix]</span></div>'
        for f in fixes
    ])]
    return f"""
    <div class="issues-block" style="margin-top:8px">
      <div class="issues-label" style="color:#0369a1">Toegepaste fixes (backup: manifest.json.bak)</div>
      {"".join(rows[0])}
    </div>"""


def maak_rapport(results: list, root: Path) -> str:
    tot   = len(results)
    ok    = sum(1 for r in results if r["status"] == "ok")
    warn  = sum(1 for r in results if r["status"] == "warn")
    err   = sum(1 for r in results if r["status"] == "error")
    fixed = sum(1 for r in results if r.get("fixes"))
    ts    = datetime.now().strftime("%d-%m-%Y %H:%M")

    kaarten = []
    for idx, r in enumerate(results):
        auto_open = "open" if r["status"] == "error" else ""
        border = "card-err" if r["status"] == "error" else "card-warn" if r["status"] == "warn" else ""
        ms_tag = '<span class="ms-tag">MS20-24</span>' if r["ms20_24"] else '<span class="ms-tag ms24">MS24</span>'

        fix_badge = f'<span class="badge fix">{len(r["fixes"])} fix</span>' if r.get("fixes") else ""
        kaarten.append(f"""
        <details class="card {border}" {'open' if auto_open else ''}>
          <summary>
            <div class="sum-left">
              <span class="mod-title">{r['title']}</span>
              <span class="mod-sub">{r['creator']} · {r['content_type']} {ms_tag}</span>
              <span class="mod-path">📁 {r['full_path']}</span>
            </div>
            <div class="sum-right" style="display:flex;gap:4px;align-items:flex-start">{fix_badge}{html_badge(r['status'])}</div>
          </summary>
          <div class="card-body">
            <div class="detail-grid">
              <span class="dk">Mapnaam</span><span class="dv">{r['folder_name']}</span>
              <span class="dk">Categorie</span><span class="dv">{r['categorie']}</span>
              <span class="dk">Volledig pad</span><span class="dv">{r['full_path']}</span>
              <span class="dk">Package versie</span><span class="dv">{r['pkg_ver']}</span>
              <span class="dk">Min. game versie</span><span class="dv">{r['min_ver']}</span>
              <span class="dk">Compat. versie</span><span class="dv">{r['compat_ver']}</span>
              <span class="dk">Order hint</span><span class="dv">{r['order_hint']}</span>
              <span class="dk">Layout entries</span><span class="dv">{r['entry_count']}</span>
            </div>
            <div class="issues-block">
              <div class="issues-label">Bevindingen</div>
              {html_issues(r['issues'])}
            </div>
            {html_fixes(r.get('fixes', []))}
          </div>
        </details>""")

    kaarten_html = "\n".join(kaarten)

    return f"""<!DOCTYPE html>
<html lang="nl">
<head>
<meta charset="UTF-8">
<title>MSFS 2024 Mod Rapport</title>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{ font-family: system-ui, sans-serif; background: #f5f5f5; color: #1a1a1a; padding: 2rem; }}
  h1 {{ font-size: 20px; font-weight: 600; margin-bottom: 4px; }}
  .sub {{ font-size: 13px; color: #666; margin-bottom: 1.5rem; }}
  .summary {{ display: grid; grid-template-columns: repeat(5, 1fr); gap: 12px; margin-bottom: 1.5rem; }}
  .metric {{ background: #fff; border-radius: 10px; padding: 14px 18px; box-shadow: 0 1px 3px rgba(0,0,0,.08); }}
  .metric-label {{ font-size: 12px; color: #888; margin-bottom: 4px; }}
  .metric-val {{ font-size: 26px; font-weight: 600; }}
  .metric-val.ok  {{ color: #0d7a5f; }}
  .metric-val.warn{{ color: #b45309; }}
  .metric-val.err {{ color: #b91c1c; }}
  .metric-val.fix {{ color: #0369a1; }}
  .badge.fix  {{ background: #e0f2fe; color: #0369a1; }}
  .dot.fix    {{ color: #0369a1; }}
  .fix-row    {{ background: #f0f9ff; }}
  .filter-bar {{ display: flex; gap: 8px; margin-bottom: 1rem; flex-wrap: wrap; }}
  .filter-bar button {{ font-size: 13px; padding: 5px 14px; border-radius: 99px; border: 1px solid #ddd; background: #fff; cursor: pointer; }}
  .filter-bar button.active {{ background: #1a1a1a; color: #fff; border-color: #1a1a1a; }}
  .cards {{ display: flex; flex-direction: column; gap: 8px; }}
  .card {{ background: #fff; border: 1px solid #e5e5e5; border-radius: 10px; overflow: hidden; box-shadow: 0 1px 2px rgba(0,0,0,.05); }}
  .card-err  {{ border-color: #fca5a5; }}
  .card-warn {{ border-color: #fcd34d; }}
  summary {{ display: flex; align-items: flex-start; justify-content: space-between; padding: 12px 16px; cursor: pointer; gap: 12px; list-style: none; }}
  summary::-webkit-details-marker {{ display: none; }}
  summary:hover {{ background: #fafafa; }}
  .sum-left {{ display: flex; flex-direction: column; gap: 2px; min-width: 0; flex: 1; }}
  .mod-title {{ font-size: 14px; font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
  .mod-sub {{ font-size: 12px; color: #666; }}
  .mod-path {{ font-size: 11px; color: #999; font-family: monospace; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
  .sum-right {{ flex-shrink: 0; padding-top: 2px; }}
  .badge {{ font-size: 11px; padding: 2px 10px; border-radius: 99px; font-weight: 600; }}
  .badge.ok   {{ background: #dcfce7; color: #166534; }}
  .badge.warn {{ background: #fef3c7; color: #92400e; }}
  .badge.err  {{ background: #fee2e2; color: #991b1b; }}
  .ms-tag {{ font-size: 10px; padding: 1px 7px; border-radius: 99px; background: #e0e7ff; color: #3730a3; margin-left: 6px; }}
  .ms-tag.ms24 {{ background: #d1fae5; color: #065f46; }}
  .card-body {{ border-top: 1px solid #f0f0f0; padding: 12px 16px; }}
  .detail-grid {{ display: grid; grid-template-columns: 130px 1fr; gap: 2px 12px; font-size: 12px; margin-bottom: 12px; background: #fafafa; padding: 10px; border-radius: 6px; }}
  .dk {{ color: #888; padding: 2px 0; }}
  .dv {{ font-family: monospace; color: #1a1a1a; padding: 2px 0; word-break: break-all; }}
  .issues-block {{ display: flex; flex-direction: column; gap: 4px; }}
  .issues-label {{ font-size: 11px; font-weight: 600; color: #888; text-transform: uppercase; letter-spacing: .05em; margin-bottom: 4px; }}
  .issue {{ font-size: 13px; display: flex; gap: 8px; align-items: flex-start; padding: 4px 0; border-bottom: 1px solid #f5f5f5; }}
  .issue:last-child {{ border-bottom: none; }}
  .dot {{ font-size: 13px; flex-shrink: 0; font-weight: 700; }}
  .dot.ok   {{ color: #0d7a5f; }}
  .dot.warn {{ color: #b45309; }}
  .dot.err  {{ color: #b91c1c; }}
  .cat {{ font-size: 11px; color: #aaa; margin-left: 4px; }}
  .hidden {{ display: none !important; }}
</style>
</head>
<body>
<h1>MSFS 2024 Mod Rapport</h1>
<p class="sub">Root: {root} &nbsp;·&nbsp; Gegenereerd: {ts}</p>

<div class="summary">
  <div class="metric"><div class="metric-label">Totaal mods</div><div class="metric-val">{tot}</div></div>
  <div class="metric"><div class="metric-label">Geslaagd</div><div class="metric-val ok">{ok}</div></div>
  <div class="metric"><div class="metric-label">Waarschuwingen</div><div class="metric-val warn">{warn}</div></div>
  <div class="metric"><div class="metric-label">Fouten</div><div class="metric-val err">{err}</div></div>
  <div class="metric"><div class="metric-label">Auto-fixes</div><div class="metric-val fix">{fixed}</div></div>
</div>

<div class="filter-bar">
  <button class="active" onclick="filter('all',this)">Alle ({tot})</button>
  <button onclick="filter('ok',this)">✓ OK ({ok})</button>
  <button onclick="filter('warn',this)">⚠ Waarschuwingen ({warn})</button>
  <button onclick="filter('err',this)">✗ Fouten ({err})</button>
</div>

<div class="cards" id="cards">
{kaarten_html}
</div>

<script>
function filter(type, btn) {{
  document.querySelectorAll('.filter-bar button').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  document.querySelectorAll('.card').forEach(card => {{
    if (type === 'all') {{ card.classList.remove('hidden'); return; }}
    const isErr  = card.classList.contains('card-err');
    const isWarn = card.classList.contains('card-warn') && !isErr;
    const isOk   = !isErr && !isWarn;
    if (type === 'err'  && isErr)  card.classList.remove('hidden');
    else if (type === 'warn' && isWarn) card.classList.remove('hidden');
    else if (type === 'ok'   && isOk)   card.classList.remove('hidden');
    else card.classList.add('hidden');
  }});
}}
</script>
</body>
</html>"""


# ── Main ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    if not ROOT.exists():
        print(f"FOUT: map niet gevonden: {ROOT}")
        print("Pas de ROOT variabele bovenin het script aan.")
        input("\nDruk Enter om af te sluiten...")
        sys.exit(1)

    results = scan_mods(ROOT)

    html = maak_rapport(results, ROOT)
    RAPPORT.write_text(html, encoding="utf-8")

    fixed = sum(1 for r in results if r.get("fixes"))
    print(f"\n── Klaar ──")
    print(f"  Totaal   : {len(results)}")
    print(f"  OK       : {sum(1 for r in results if r['status']=='ok')}")
    print(f"  Warn     : {sum(1 for r in results if r['status']=='warn')}")
    print(f"  Fouten   : {sum(1 for r in results if r['status']=='error')}")
    if AUTO_FIX or FIX_MD5:
        print(f"  Auto-fix : {fixed} mods aangepast (backup: *.json.bak)")
    print(f"\nRapport: {RAPPORT}")

    # Rapport direct openen in browser
    import webbrowser
    webbrowser.open(RAPPORT.as_uri())

    input("\nDruk Enter om af te sluiten...")
