# AutoM DSCSA Test Kit

Test your pharmacy DSCSA compliance software with **real FDA recall data** - no physical barcode scanner needed.

## Quick Start (5 minutes)

### Step 1: Get the Data
```bash
python3 harvest_fda.py
```
This pulls hundreds of real recalled drugs (with real lot numbers and expiration dates) from the FDA's openFDA enforcement database. Takes about 2-3 minutes. Outputs `fda_recalls.json`.

### Step 2: Open the Test Kit
Open `index.html` in any browser. It automatically loads the FDA data.

### Step 3: Test AutoM (pick one method)

**Method A - Copy/Paste (easiest)**
1. Generate a test session in the web app
2. Click "Copy Scan String" on any product card
3. Switch to AutoM, click in the scan input field
4. Ctrl+V to paste - the scan string includes the GS separator character

**Method B - AutoHotKey Virtual Scanner (best for batch testing)**
1. Install [AutoHotKey v2](https://www.autohotkey.com/) on Windows
2. Generate a session in the web app
3. Click "Export AHK Script" - saves a .ahk file
4. Run the .ahk file
5. Click on AutoM's scan input field
6. Press F5 to send each scan (or run `virtual_scanner.ahk` for the full GUI)

**Method C - Phone Scanner (visual verification)**
1. Click any barcode in the web app to show it fullscreen
2. Use a barcode scanner app on your phone (e.g., Scandit, Barcode Scanner+)
3. Point phone camera at the DataMatrix on your computer screen

**Method D - Print & Scan**
1. Click "Print Barcodes" to print barcode sheets
2. Scan printed barcodes with any USB 2D barcode scanner

## What's in the Box

| File | Purpose |
|------|---------|
| `index.html` | Web app - generates barcodes, manages sessions, exports data |
| `harvest_fda.py` | Pulls real FDA recall data (run this first) |
| `fda_recalls.json` | Generated database of recalled products |
| `virtual_scanner.ahk` | Windows AutoHotKey script - simulates USB barcode scanner |

## Test Scenarios

| Scenario | What it Tests |
|----------|--------------|
| Mixed Session | Real-world receiving: normal + recalled + expired |
| Clean Receiving | All products pass verification |
| All Recalled | Every product should trigger recall alert |
| All Expired | Every product should flag as expired |
| Hidden Recall | 1 recalled product hidden in normal batch |
| Near-Expiry | Products expiring within 30/60/90 days |
| Class I Only | Most serious recalls (health hazard) |
| Suspect Product | Triggers investigation workflow + 24hr timer |
| Duplicate Serial | Tests serial number uniqueness detection |
| Full Audit | 50+ products - simulates PBM audit response |
| Stress Test | 100+ products - performance testing |

## Barcode Format

Every barcode follows the GS1 DataMatrix standard used on real drug bottles:

```
01[GTIN-14]17[YYMMDD]10[LOT]<GS>21[SERIAL]
```

- `01` = GTIN-14 (contains the NDC)
- `17` = Expiration date
- `10` = Lot/batch number
- `<GS>` = ASCII 29 group separator
- `21` = Serial number

## Data Sources

All recall data comes from the [openFDA Drug Enforcement API](https://open.fda.gov/apis/drug/enforcement/), which is the official FDA database of drug recalls. Lot numbers, NDCs, and expiration dates are real.

## Requirements

- Python 3.6+ (for harvest_fda.py)
- Any modern web browser (for index.html)
- AutoHotKey v2 on Windows (optional, for virtual_scanner.ahk)
- No other dependencies
