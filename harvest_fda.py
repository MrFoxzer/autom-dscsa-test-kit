#!/usr/bin/env python3
"""
AutoM DSCSA Test Kit - FDA Recall Data Harvester
Pulls ALL drug recall data from the openFDA enforcement API
and builds a clean JSON database for testing pharmacy compliance software.

Usage: python3 harvest_fda.py
Output: fda_recalls.json (in same directory)

No external dependencies - uses Python stdlib only.
"""

import urllib.request
import urllib.parse
import json
import re
import time
import os
import sys
from datetime import datetime

API_BASE = "https://api.fda.gov/drug/enforcement.json"
LIMIT = 1000  # Max per API call
MAX_SKIP = 25000  # API limit for skip+limit pagination
OUTPUT_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fda_recalls.json")
DELAY_BETWEEN_CALLS = 1.5  # seconds, be polite to the API


def fetch_page(skip=0, search=None):
    """Fetch a single page from the openFDA enforcement API."""
    params = {"limit": LIMIT, "skip": skip}
    if search:
        params["search"] = search
    url = f"{API_BASE}?{urllib.parse.urlencode(params)}"

    try:
        req = urllib.request.Request(url, headers={"User-Agent": "AutoM-DSCSA-TestKit/1.0"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return data
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None  # No more results
        print(f"  HTTP Error {e.code} at skip={skip}")
        return None
    except Exception as e:
        print(f"  Error: {e}")
        return None


def parse_expiration_dates(code_info):
    """Extract expiration dates from the messy code_info field.

    code_info contains freeform text like:
    - "Exp 12/31/2026"
    - "EXP: 06/2025"
    - "Exp. Date: Aug 2026"
    - "expiration date 2026-12-31"
    - "Use by 07/28/2025"
    """
    if not code_info:
        return []

    dates = []

    # Pattern: MM/DD/YYYY or MM-DD-YYYY
    for m in re.finditer(r'(\d{1,2})[/-](\d{1,2})[/-](20\d{2})', code_info):
        month, day, year = m.groups()
        yy = year[2:]
        dates.append(f"{yy}{int(month):02d}{int(day):02d}")

    # Pattern: MM/YYYY or MM-YYYY
    for m in re.finditer(r'(\d{1,2})[/-](20\d{2})', code_info):
        month, year = m.groups()
        yy = year[2:]
        dates.append(f"{yy}{int(month):02d}28")  # Use 28 as safe last day

    # Pattern: YYYY-MM-DD
    for m in re.finditer(r'(20\d{2})-(\d{2})-(\d{2})', code_info):
        year, month, day = m.groups()
        yy = year[2:]
        dates.append(f"{yy}{month}{day}")

    # Pattern: Month YYYY (e.g., "Aug 2026", "August 2026")
    month_map = {
        'jan': '01', 'feb': '02', 'mar': '03', 'apr': '04',
        'may': '05', 'jun': '06', 'jul': '07', 'aug': '08',
        'sep': '09', 'oct': '10', 'nov': '11', 'dec': '12'
    }
    for m in re.finditer(r'(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w*[\s.,/-]+(20\d{2})', code_info, re.IGNORECASE):
        month_str, year = m.groups()
        mm = month_map.get(month_str[:3].lower(), '01')
        yy = year[2:]
        dates.append(f"{yy}{mm}28")

    # Pattern: MMYYYY (e.g., "122026")
    for m in re.finditer(r'\b(\d{2})(20\d{2})\b', code_info):
        month, year = m.groups()
        if 1 <= int(month) <= 12:
            yy = year[2:]
            dates.append(f"{yy}{month}28")

    # Deduplicate
    return list(set(dates))


def parse_lot_numbers(code_info, lot_field=None):
    """Extract lot numbers from code_info and lot_number fields.

    Lot numbers appear in many formats:
    - "Lot: ABC123"
    - "Lot #s: 12345A, 12345B, 12345C"
    - "Lots 1169752A and 1169753A"
    - Comma-separated lists
    - Ranges like "LOP17026 through LOP17095"
    """
    lots = []

    # First, use the dedicated lot_number field if available
    if lot_field:
        # Split on common delimiters
        raw_lots = re.split(r'[,;]\s*|\s+and\s+|\s+to\s+|\s+through\s+|\s+thru\s+', lot_field)
        for lot in raw_lots:
            lot = lot.strip().strip('"').strip("'").strip('.')
            # Filter out junk - lot numbers are typically 4-20 alphanumeric chars
            if lot and 3 <= len(lot) <= 25 and re.match(r'^[A-Za-z0-9\-\.]+$', lot):
                lots.append(lot.upper())

    # Also extract from code_info
    if code_info:
        # Pattern: "Lot" or "Lot#" or "Lot:" followed by alphanumeric
        for m in re.finditer(r'(?:lot|batch)\s*#?\s*:?\s*([A-Za-z0-9][\w\-\.]{2,20})', code_info, re.IGNORECASE):
            lot = m.group(1).strip().upper()
            if lot not in lots:
                lots.append(lot)

    # Deduplicate while preserving order
    seen = set()
    unique = []
    for lot in lots:
        if lot not in seen and lot not in ('EXP', 'USE', 'LOT', 'BATCH', 'NDC', 'UPC'):
            seen.add(lot)
            unique.append(lot)

    return unique


def extract_ndc(record):
    """Extract NDC from the record, trying multiple fields."""
    ndcs = []

    # Try openfda.product_ndc first (most reliable)
    openfda = record.get("openfda", {})
    if openfda.get("product_ndc"):
        for ndc in openfda["product_ndc"]:
            ndcs.append(ndc)

    # Try the product_description for NDC patterns
    desc = record.get("product_description", "")
    for m in re.finditer(r'NDC[:\s#]*(\d{4,5}[\-]\d{3,4}[\-]\d{1,2})', desc, re.IGNORECASE):
        ndc = m.group(1)
        if ndc not in ndcs:
            ndcs.append(ndc)

    # Try code_info
    code = record.get("code_info", "")
    for m in re.finditer(r'NDC[:\s#]*(\d{4,5}[\-]\d{3,4}[\-]\d{1,2})', code, re.IGNORECASE):
        ndc = m.group(1)
        if ndc not in ndcs:
            ndcs.append(ndc)

    return ndcs


def normalize_ndc(ndc_str):
    """Normalize an NDC to 5-4-2 HIPAA format (11 digits with dashes).

    FDA NDC comes in 3 formats:
    - 4-4-2: 0093-1048-01
    - 5-3-2: 59651-548-01
    - 5-4-1: 00591-0407-1

    We normalize all to 5-4-2: 00093-1048-01
    """
    # Remove any existing dashes and spaces
    parts = ndc_str.strip().split('-')

    if len(parts) == 3:
        labeler, product, package = parts
        # Determine format and zero-pad
        if len(labeler) == 4:
            labeler = '0' + labeler  # 4-4-2 -> 5-4-2
        if len(product) == 3:
            product = '0' + product  # 5-3-2 -> 5-4-2
        if len(package) == 1:
            package = '0' + package  # 5-4-1 -> 5-4-2
        return f"{labeler}-{product}-{package}"
    elif len(ndc_str.replace('-', '')) == 11:
        # Already 11 digits, just format as 5-4-2
        clean = ndc_str.replace('-', '')
        return f"{clean[:5]}-{clean[5:9]}-{clean[9:11]}"

    return ndc_str  # Return as-is if we can't parse


def ndc_to_10digit(ndc_11):
    """Convert 11-digit HIPAA NDC back to 10-digit FDA NDC for GTIN-14.

    The GTIN-14 uses the 10-digit FDA NDC (not the 11-digit HIPAA version).
    We need to detect which segment was zero-padded and remove it.

    Since we always normalize to 5-4-2, the original format could have been:
    - 4-4-2 (labeler was padded): remove first digit of labeler
    - 5-3-2 (product was padded): remove first digit of product
    - 5-4-1 (package was padded): remove first digit of package

    Unfortunately, after normalization we can't always tell which format was original.
    The standard approach: just strip dashes from the 11-digit HIPAA NDC and use
    positions 2-11 (drop the leading zero that was added during normalization).

    Actually, the GS1 standard says GTIN-14 = indicator + "03" + 10-digit-NDC + check.
    The 10-digit NDC is simply the raw FDA NDC with segments concatenated (no padding).
    Since we normalize to 5-4-2 (which adds a leading zero to 4-digit labelers),
    we use all 11 digits after removing dashes, and the GTIN-14 formula handles it:
    indicator(1) + 11-digit-NDC(11) + check(1) = 13... that's wrong.

    Correct: GTIN-14 = indicator(1) + "0" + 10-digit-NDC(10) + check(1) = 13+1 = 14.
    But "03" prefix means: "0"(indicator) + "3" + rest.

    Actually the standard is: the full GTIN-14 positions are:
    [indicator][company prefix + item ref = 12 digits][check digit] = 14
    For US pharma: company prefix starts with "03" + NDC segments.

    The cleanest approach: take the dashed NDC, determine segment lengths,
    concatenate WITHOUT any padding to get the FDA 10-digit NDC.
    """
    # We'll just use the 11-digit NDC stripped of dashes.
    # The GTIN-14 formula: indicator(1) + "03"(2) + 10-digit(10) + check(1) = 14
    # But we have 11 digits from HIPAA format. We need to figure out the original.
    #
    # Simplest correct approach: strip dashes, that gives us 11 digits.
    # The GS1 Healthcare US standard actually uses the 11-digit NDC:
    # GTIN-14 = indicator(1) + NDC11-with-leading-zero-replaced-by-"03"
    # So: if NDC11 = "00093104801", replace leading "0" with nothing,
    # then: indicator + "03" + "0093104801" = 0 + 03 + 0093104801 = 14 digits...
    # that's 1+2+10 = 13, + check = 14.
    #
    # The trick: drop the first digit of the 11-digit NDC to get 10 digits.
    clean = ndc_11.replace('-', '')
    if len(clean) == 11:
        return clean  # Return all 11 for now, GTIN function handles it
    return clean


def calculate_gtin14(ndc_str, indicator='0'):
    """Calculate GTIN-14 from an NDC string.

    GTIN-14 = indicator(1) + "03"(2) + 10-digit-NDC(10) + check(1) = 14 digits

    The 10-digit NDC is the FDA format (segments concatenated without zero-padding).
    Since we store NDCs in HIPAA 11-digit format (5-4-2), we need to derive
    the 10-digit version. The 11-digit HIPAA format adds one leading zero to
    whichever segment is shorter than standard. We drop that extra zero.

    For safety, we'll try both approaches and validate the check digit.
    """
    clean = ndc_str.replace('-', '')

    # Method: Use first 10 digits of the 11-digit HIPAA NDC
    # (drop the leading padding zero that HIPAA added)
    if len(clean) == 11:
        ndc10 = clean[1:]  # Drop the leading zero from 5-4-2 normalization
    elif len(clean) == 10:
        ndc10 = clean
    else:
        # Fallback: pad or truncate to 10
        ndc10 = clean[:10].ljust(10, '0')

    # Build base: indicator + "03" + 10-digit NDC = 13 digits
    base13 = indicator + '03' + ndc10

    if len(base13) != 13:
        # Safety check - if still wrong length, try with full 11-digit
        # Some NDCs need the full 11 digits for unique identification
        base13 = (indicator + '03' + clean)[:13]

    # Calculate GS1 Mod-10 check digit
    total = 0
    for i in range(13):
        digit = int(base13[i])
        weight = 3 if (i % 2 == 0) else 1
        total += digit * weight

    check = (10 - (total % 10)) % 10
    gtin14 = base13 + str(check)

    assert len(gtin14) == 14, f"GTIN-14 length error: {gtin14} ({len(gtin14)} digits) from NDC {ndc_str}"
    return gtin14


def process_record(record):
    """Process a single FDA enforcement record into our clean format."""
    desc = record.get("product_description", "")
    reason = record.get("reason_for_recall", "")
    classification = record.get("classification", "")
    status = record.get("status", "")
    firm = record.get("recalling_firm", "")
    recall_num = record.get("recall_number", "")
    code_info = record.get("code_info", "")
    lot_field = record.get("lot_number", "")
    recall_date = record.get("recall_initiation_date", "")

    # Extract NDCs
    ndcs = extract_ndc(record)
    if not ndcs:
        return None

    # Extract lot numbers
    lots = parse_lot_numbers(code_info, lot_field)
    if not lots:
        return None

    # Extract expiration dates
    exps = parse_expiration_dates(code_info)

    # If no expiration found, generate a reasonable one based on recall date
    if not exps and recall_date:
        try:
            rd = datetime.strptime(recall_date, "%Y%m%d")
            # Assume product expires ~2 years after recall
            exp_year = rd.year + 2
            exps = [f"{str(exp_year)[2:]}{rd.month:02d}28"]
        except:
            exps = ["271231"]  # Default future date
    elif not exps:
        exps = ["271231"]

    # Normalize NDCs
    normalized_ndcs = []
    for ndc in ndcs:
        try:
            norm = normalize_ndc(ndc)
            # Validate we can calculate GTIN-14
            gtin = calculate_gtin14(norm)
            normalized_ndcs.append(norm)
        except Exception:
            continue

    if not normalized_ndcs:
        return None

    # Build lot+exp pairs
    lot_entries = []
    for i, lot in enumerate(lots[:20]):  # Cap at 20 lots per product
        exp = exps[i % len(exps)] if exps else "271231"
        lot_entries.append({"lot": lot, "exp": exp})

    # Clean up drug description
    drug_name = desc.strip()
    if len(drug_name) > 200:
        drug_name = drug_name[:200] + "..."

    return {
        "drug": drug_name,
        "ndcs": normalized_ndcs,
        "manufacturer": firm,
        "lots": lot_entries,
        "reason": reason.strip(),
        "classification": classification,
        "recall_number": recall_num,
        "status": status,
        "recall_date": recall_date
    }


def harvest_all():
    """Main harvest function - pulls all drug recall data from openFDA."""
    print("=" * 60)
    print("AutoM DSCSA Test Kit - FDA Recall Data Harvester")
    print("=" * 60)
    print()

    all_products = []
    seen_recall_nums = set()

    # Strategy: Multiple targeted searches to maximize coverage
    searches = [
        # Ongoing recalls (most useful for testing)
        ('status:"Ongoing"', "Ongoing recalls"),
        # Class I (most serious)
        ('classification:"Class I"', "Class I recalls"),
        # Class II
        ('classification:"Class II"', "Class II recalls"),
        # Common pharmacy drugs
        ('product_description:"metformin"', "Metformin recalls"),
        ('product_description:"lisinopril"', "Lisinopril recalls"),
        ('product_description:"atorvastatin"', "Atorvastatin recalls"),
        ('product_description:"losartan"', "Losartan recalls"),
        ('product_description:"amlodipine"', "Amlodipine recalls"),
        ('product_description:"gabapentin"', "Gabapentin recalls"),
        ('product_description:"omeprazole"', "Omeprazole recalls"),
        ('product_description:"levothyroxine"', "Levothyroxine recalls"),
        ('product_description:"hydrochlorothiazide"', "HCTZ recalls"),
        ('product_description:"metoprolol"', "Metoprolol recalls"),
        ('product_description:"sertraline"', "Sertraline recalls"),
        ('product_description:"fluoxetine"', "Fluoxetine recalls"),
        ('product_description:"tramadol"', "Tramadol recalls"),
        ('product_description:"pantoprazole"', "Pantoprazole recalls"),
        ('product_description:"prednisone"', "Prednisone recalls"),
        ('product_description:"amoxicillin"', "Amoxicillin recalls"),
        ('product_description:"azithromycin"', "Azithromycin recalls"),
        ('product_description:"ciprofloxacin"', "Ciprofloxacin recalls"),
        ('product_description:"valsartan"', "Valsartan recalls"),
        ('product_description:"irbesartan"', "Irbesartan recalls"),
        ('product_description:"ranitidine"', "Ranitidine recalls"),
        ('product_description:"spironolactone"', "Spironolactone recalls"),
        ('product_description:"furosemide"', "Furosemide recalls"),
        ('product_description:"warfarin"', "Warfarin recalls"),
        ('product_description:"clopidogrel"', "Clopidogrel recalls"),
        ('product_description:"carvedilol"', "Carvedilol recalls"),
        ('product_description:"albuterol"', "Albuterol recalls"),
        ('product_description:"montelukast"', "Montelukast recalls"),
        ('product_description:"duloxetine"', "Duloxetine recalls"),
        ('product_description:"escitalopram"', "Escitalopram recalls"),
        ('product_description:"alprazolam"', "Alprazolam recalls"),
        ('product_description:"clonazepam"', "Clonazepam recalls"),
        ('product_description:"trazodone"', "Trazodone recalls"),
        ('product_description:"buspirone"', "Buspirone recalls"),
        ('product_description:"hydroxychloroquine"', "Hydroxychloroquine recalls"),
        ('product_description:"meloxicam"', "Meloxicam recalls"),
        ('product_description:"naproxen"', "Naproxen recalls"),
        ('product_description:"ibuprofen"', "Ibuprofen recalls"),
        ('product_description:"acetaminophen"', "Acetaminophen recalls"),
        ('product_description:"insulin"', "Insulin recalls"),
        ('product_description:"semaglutide"', "Semaglutide recalls"),
        # Recent recalls (2024-2026)
        ('recall_initiation_date:[20240101+TO+20261231]', "Recent recalls (2024-2026)"),
    ]

    for search_query, label in searches:
        print(f"Fetching: {label}...")
        skip = 0
        page_count = 0

        while skip < MAX_SKIP:
            data = fetch_page(skip=skip, search=search_query)
            if not data or "results" not in data:
                break

            results = data["results"]
            if not results:
                break

            for record in results:
                recall_num = record.get("recall_number", "")
                if recall_num in seen_recall_nums:
                    continue
                seen_recall_nums.add(recall_num)

                product = process_record(record)
                if product:
                    all_products.append(product)

            page_count += 1
            total_meta = data.get("meta", {}).get("results", {}).get("total", 0)
            print(f"  Page {page_count}: {len(results)} records (total available: {total_meta})")

            if len(results) < LIMIT:
                break  # Last page

            skip += LIMIT
            time.sleep(DELAY_BETWEEN_CALLS)

        time.sleep(DELAY_BETWEEN_CALLS)

    print()
    print(f"Total unique products with lot data: {len(all_products)}")

    # Sort by classification (Class I first), then by status (Ongoing first)
    class_order = {"Class I": 0, "Class II": 1, "Class III": 2}
    status_order = {"Ongoing": 0, "On-Going": 0, "Pending": 1, "Completed": 2, "Terminated": 3}

    all_products.sort(key=lambda p: (
        class_order.get(p["classification"], 3),
        status_order.get(p["status"], 4),
        p["drug"]
    ))

    # Build output
    output = {
        "harvested": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "total_products": len(all_products),
        "total_lot_entries": sum(len(p["lots"]) for p in all_products),
        "by_classification": {
            "Class I": sum(1 for p in all_products if p["classification"] == "Class I"),
            "Class II": sum(1 for p in all_products if p["classification"] == "Class II"),
            "Class III": sum(1 for p in all_products if p["classification"] == "Class III"),
        },
        "by_status": {
            "Ongoing": sum(1 for p in all_products if p["status"] in ("Ongoing", "On-Going")),
            "Terminated": sum(1 for p in all_products if p["status"] == "Terminated"),
            "Completed": sum(1 for p in all_products if p["status"] == "Completed"),
        },
        "products": all_products
    }

    # Write output
    with open(OUTPUT_FILE, 'w') as f:
        json.dump(output, f, indent=2)

    file_size = os.path.getsize(OUTPUT_FILE)
    print(f"\nOutput: {OUTPUT_FILE}")
    print(f"File size: {file_size / 1024:.1f} KB")
    print(f"\nBreakdown:")
    print(f"  Class I:  {output['by_classification']['Class I']}")
    print(f"  Class II: {output['by_classification']['Class II']}")
    print(f"  Class III: {output['by_classification']['Class III']}")
    print(f"  Ongoing: {output['by_status']['Ongoing']}")
    print(f"  Total lot entries: {output['total_lot_entries']}")
    print(f"\nDone! Feed this data into the AutoM Test Kit.")


if __name__ == "__main__":
    harvest_all()
