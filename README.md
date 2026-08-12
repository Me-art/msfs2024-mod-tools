# MSFS 2024 Mod Tools

**K_msfs2024_validator** & **K_msfs2024_cleanup** — a lightweight Python toolset for validating and cleaning up your MSFS 2024 mod library.

---

## Background

Following Simupdate 5 for MSFS 2024, frequent CTDs (crashes to desktop) and camera bugs started occurring at certain airports. The root cause was mods that do not meet the stricter requirements of SDK version 1.6.25 and above. With a library of hundreds of mods spread across a deeply nested folder structure, manual inspection was not a viable option.

These two scripts work together as an integrated workflow: the validator analyses and reports, while the cleanup removes problematic mods based on that report.

---

## Workflow

1. **Run the validator** — a report is generated and automatically opens in the browser.
2. **Review the report** — inspect errors and warnings per mod.
3. **Run the cleanup** — select problematic mods and move them to a recycle bin folder.
4. **Launch MSFS 2024** — if everything is stable, empty the recycle bin. Optionally re-run the validator for an updated report.

---

## Requirements

- Python 3.x (with PATH enabled during installation)
- Windows 10/11
- MSFS 2024 mod library organised in a folder structure under a single root folder

---

## K_msfs2024_validator

The validator recursively scans the entire mod library for every `manifest.json`. For each mod found, two core files are validated and optionally auto-repaired.

### Validation of manifest.json

| Field | What is checked |
|---|---|
| `package_version` | Must follow semver format, e.g. `1.2.3` |
| `minimum_game_version` | Must be ≥ `1.0.0` for native MSFS 2024 mods |
| `content_type` | Must be a recognised value (`scenery`, `aircraft`, `livery`, `input_profile`, etc.) |
| `minimum_compatibility_version` | Required from SDK v1.6.25 — absence flags an outdated mod |
| `package_order_hint` | Recommended for scenery mods to ensure predictable load order |
| `title` / `creator` | Required informational fields |

### Validation of layout.json

- Presence and content of the `content` array
- Valid `path` field on every entry
- Presence of `md5` checksums and `size` values — missing checksums are a common cause of load errors in MSFS 2024
- Whether files listed in `layout.json` actually exist on disk

### Compatibility tiers

Mods are categorised based on their folder location:

- **MS20-24** — mods created for MSFS 2020 but functional in 2024; assessed more leniently
- **MS24** — native MSFS 2024 mods; stricter validation rules apply

### Auto-fix

When `AUTO_FIX = True`, the script applies safe corrections directly to files. A `.bak` backup is created before every write operation.

Applied fixes:
- Missing `minimum_compatibility_version` → set to the same value as `minimum_game_version`
- Missing `package_order_hint` on scenery mods → set to `CUSTOM_WORLD_SCENERY`
- Missing `title` → filled with the mod's folder name
- Missing `creator` → set to `unknown`
- Non-semver `package_version` → normalised (e.g. `1` becomes `1.0.0`)

### MD5 cache

When `FIX_MD5 = True`, the script calculates missing md5 checksums and file sizes in `layout.json`. Results are cached based on each file's modification date, making subsequent runs significantly faster. The cache is stored as `msfs2024_md5cache.json` alongside the report.

### HTML report

After completion, `msfs2024_mod_rapport.html` is saved to the desktop and automatically opens in the browser. It includes:

- A summary panel with totals: passed, warnings, errors, and auto-fixes applied
- Filter buttons to switch between OK / Warning / Error views
- A collapsible card per mod with full details: path, version numbers, content type, findings, and applied fixes
- Mods with errors are expanded by default
- An **MS20-24** or **MS24** badge indicates the compatibility tier

---

## K_msfs2024_cleanup

The cleanup reads the existing HTML report and extracts all mods where files are missing on disk. The validator does not need to be re-run first.

### How it works

1. Parses the report for mods flagged as having missing files on disk
2. Sorts them by number of missing files (most damaged at the top)
3. Presents a numbered list and asks what to do:

| Option | Action |
|---|---|
| `A` | Move all listed mods to the recycle bin |
| `N` | Specify numbers or ranges, e.g. `1 3 5-8` |
| `Q` | Exit without making any changes |

4. After confirmation, selected mod folders are moved to `MSFS2024_Cleanup_Prullenbak` on the desktop
5. A timestamped log file is written recording the status of every action

> **Nothing is permanently deleted.** You empty the recycle bin folder yourself once MSFS is confirmed stable.

### Symlink exceptions

The validator skips mods installed via a symbolic link (symlink). Tools such as FSDT/GSX install via an Addon Manager that creates symlinks pointing to the Community folder. These are deliberately ignored to prevent false positives.

---

## Configuration

Edit these settings at the top of `K_msfs2024_validator.py`:

| Setting | Description |
|---|---|
| `ROOT` | Path to your mod library (default: `G:\MSFS_Addons_2024`) |
| `AUTO_FIX` | Enable to automatically apply safe manifest fixes |
| `FIX_MD5` | Enable to calculate missing md5/size values in layout.json |
| `CACHE_PAD` | Location of the md5 cache (default: desktop) |

---

## Design choice: safety over completeness

These scripts are deliberately conservative. Technically, more errors in mod files could be corrected automatically — for example rewriting `content_type` values, adjusting `minimum_game_version`, or reconstructing missing layout entries. This was a conscious decision not to implement.

The reason is straightforward: the deeper an automatic correction reaches into a mod file, the greater the risk of rendering that mod unusable. An incorrectly set `content_type` or a wrongly adjusted game version can prevent a mod from loading altogether — or introduce instability that is hard to trace.

**All corrections applied are non-destructive:**
- Only missing but predictable values are filled in
- Formats are normalised, never reinterpreted
- A `.bak` backup is always created before any write
- The cleanup never permanently deletes anything without explicit user confirmation

Mods that cannot be safely repaired are clearly flagged in the report, leaving you in full control of what happens next.

---

## License

Personal toolset — feel free to use and adapt. Attribution appreciated.
