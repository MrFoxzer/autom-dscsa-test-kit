; ============================================================
; AutoM DSCSA Test Kit - Virtual Barcode Scanner
; Simulates a USB 2D barcode scanner in keyboard wedge mode
; ============================================================
; Requirements: AutoHotKey v2 (https://www.autohotkey.com/)
;
; HOW TO USE:
; 1. Run this script (double-click or right-click > Run)
; 2. Click "Load Scan Data" to load fda_recalls.json or a text file
; 3. Focus the AutoM application (click on its input field)
; 4. Press F5 to type a single scan string
; 5. Press F6 to start batch mode (types all scans with delay)
; 6. Press F7 to stop batch mode
; 7. Press F8 to reload data
;
; The script types each character with realistic timing (15ms)
; and sends the GS separator (ASCII 29) as a raw character.
; ============================================================

#Requires AutoHotkey v2.0
#SingleInstance Force

; ---- Configuration ----
global KEYSTROKE_DELAY := 15      ; ms between keystrokes (real scanners: 10-20ms)
global SCAN_DELAY := 2000         ; ms between scans in batch mode
global SCAN_SUFFIX := "{Enter}"   ; What scanner sends after each scan
global USE_RAW_GS := true         ; Send raw ASCII 29 for GS separator
global scanStrings := []          ; Array of scan strings to send
global currentIndex := 0          ; Current position in scan array
global batchRunning := false      ; Batch mode flag
global batchTimer := 0

; ---- GUI Setup ----
mainGui := Gui("+Resize", "AutoM Virtual Scanner v1.0")
mainGui.SetFont("s10")
mainGui.BackColor := "1a1a2e"

; Title
mainGui.SetFont("s14 bold cGreen")
mainGui.Add("Text", "w500 Center", "AutoM DSCSA Virtual Scanner")

; Status
mainGui.SetFont("s10 norm cWhite")
statusText := mainGui.Add("Text", "w500 vStatusText", "Status: No data loaded")

; Scan count
countText := mainGui.Add("Text", "w500 vCountText", "Scans: 0 loaded | Position: 0")

; Current scan preview
mainGui.SetFont("s8 cSilver")
mainGui.Add("Text", "w500", "Next scan string:")
previewEdit := mainGui.Add("Edit", "w500 h60 ReadOnly vPreviewEdit")

; Delay settings
mainGui.SetFont("s10 cWhite")
mainGui.Add("Text", "w200", "Keystroke delay (ms):")
keystrokeInput := mainGui.Add("Edit", "w80 vKeystrokeDelay", String(KEYSTROKE_DELAY))
mainGui.Add("Text", "w200", "Batch delay between scans (ms):")
batchInput := mainGui.Add("Edit", "w80 vBatchDelay", String(SCAN_DELAY))

; Buttons
mainGui.SetFont("s10 bold")
btnLoad := mainGui.Add("Button", "w150 h35", "Load Scan Data")
btnLoad.OnEvent("Click", LoadData)

btnLoadJSON := mainGui.Add("Button", "x+10 w180 h35", "Load fda_recalls.json")
btnLoadJSON.OnEvent("Click", LoadJSON)

btnGenerate := mainGui.Add("Button", "x+10 w150 h35", "Generate Test Set")
btnGenerate.OnEvent("Click", GenerateTestSet)

; Log
mainGui.SetFont("s8 norm cSilver")
mainGui.Add("Text", "xm w500", "Activity Log:")
logEdit := mainGui.Add("Edit", "w500 h150 ReadOnly vLogEdit")

; Hotkey info
mainGui.SetFont("s9 cYellow")
mainGui.Add("Text", "w500", "F5 = Single Scan | F6 = Start Batch | F7 = Stop Batch | F8 = Reload | F9 = Skip")

mainGui.Show("w530")

; ---- Functions ----

LoadData(ctrl, info) {
    global scanStrings, currentIndex

    selected := FileSelect("1",, "Load Scan Strings", "Text Files (*.txt; *.csv)")
    if !selected
        return

    content := FileRead(selected)
    lines := StrSplit(content, "`n", "`r")
    scanStrings := []

    for line in lines {
        line := Trim(line)
        if (line != "" && SubStr(line, 1, 1) != "#") {
            scanStrings.Push(line)
        }
    }

    currentIndex := 0
    UpdateStatus("Loaded " . scanStrings.Length . " scan strings from file")
    UpdatePreview()
}

LoadJSON(ctrl, info) {
    global scanStrings, currentIndex

    ; Try to find fda_recalls.json in script directory
    scriptDir := A_ScriptDir
    jsonPath := scriptDir . "\fda_recalls.json"

    if !FileExist(jsonPath) {
        jsonPath := FileSelect("1",, "Select fda_recalls.json", "JSON Files (*.json)")
        if !jsonPath
            return
    }

    try {
        content := FileRead(jsonPath)
        ; Basic JSON parsing for our specific format
        ; Extract scan-ready data from the JSON
        scanStrings := []

        ; Find all NDC, lot, and exp entries
        ; Since AHK doesn't have a JSON parser, we'll use regex
        pos := 1
        productCount := 0

        while (pos := RegExMatch(content, '"ndcs"\s*:\s*\[(.*?)\]', &ndcMatch, pos)) {
            ndcStr := ndcMatch[1]
            ; Extract first NDC
            if RegExMatch(ndcStr, '"(\d{5}-\d{4}-\d{2})"', &ndc) {
                ndcVal := ndc[1]

                ; Find lots for this product
                lotPos := ndcMatch.Pos + ndcMatch.Len
                if RegExMatch(content, '"lots"\s*:\s*\[(.*?)\]', &lotsMatch, lotPos) {
                    lotContent := lotsMatch[1]
                    lotPos2 := 1

                    while (lotPos2 := RegExMatch(lotContent, '"lot"\s*:\s*"([^"]+)".*?"exp"\s*:\s*"(\d{6})"', &lotEntry, lotPos2)) {
                        lotVal := lotEntry[1]
                        expVal := lotEntry[2]

                        ; Build scan string
                        gtin := NDCtoGTIN14(ndcVal)
                        serial := GenerateSerial()
                        scanStr := "01" . gtin . "17" . expVal . "10" . lotVal . Chr(29) . "21" . serial
                        scanStrings.Push(scanStr)

                        lotPos2 += lotEntry.Len
                        if (scanStrings.Length >= 500)
                            break
                    }
                }
                productCount++
            }
            pos += ndcMatch.Len
            if (scanStrings.Length >= 500)
                break
        }

        currentIndex := 0
        UpdateStatus("Loaded " . scanStrings.Length . " scans from " . productCount . " products (JSON)")
        UpdatePreview()
    } catch as e {
        MsgBox("Error loading JSON: " . e.Message)
    }
}

GenerateTestSet(ctrl, info) {
    global scanStrings, currentIndex

    ; Generate a quick test set with common drugs
    scanStrings := []

    ; These are real recalled products with real lot numbers
    testData := [
        {ndc: "67877-0514-90", lot: "25140249", exp: "260831"},  ; Atorvastatin - Ascend
        {ndc: "67877-0514-90", lot: "24144999", exp: "260930"},
        {ndc: "67877-0511-90", lot: "24143582", exp: "260630"},
        {ndc: "68462-0521-90", lot: "17232088", exp: "250930"},  ; Metformin ER - Glenmark
        {ndc: "68462-0521-90", lot: "17232093", exp: "250930"},
        {ndc: "00591-3746-00", lot: "1169752A", exp: "260630"},  ; Losartan - Teva
        {ndc: "00591-3746-00", lot: "1169753A", exp: "260731"},
        {ndc: "68180-0519-01", lot: "QA01081", exp: "270430"},   ; Lisinopril/HCTZ - Lupin
        {ndc: "00378-1815-77", lot: "8177720", exp: "250630"},   ; Levothyroxine - Viatris
        {ndc: "00378-1815-77", lot: "3200218", exp: "250831"},
        {ndc: "68462-0126-05", lot: "17231015", exp: "250430"},  ; Gabapentin - Glenmark
        {ndc: "68462-0126-05", lot: "17232015", exp: "250831"},
        {ndc: "29300-0187-01", lot: "GBHL24005A", exp: "261231"}, ; Bisoprolol/HCTZ
        {ndc: "82009-0022-10", lot: "C2403017", exp: "261231"},  ; Omeprazole - Dr Reddys
        {ndc: "53489-0143-01", lot: "P3314", exp: "261130"},     ; Spironolactone - Sun
        {ndc: "13668-0115-90", lot: "4DU3E016", exp: "260430"},  ; Losartan - Torrent
        {ndc: "13668-0115-90", lot: "4DU3E017", exp: "260531"},
        {ndc: "13668-0115-90", lot: "4DU3E018", exp: "260630"},
        {ndc: "31722-0701-90", lot: "LOP17026", exp: "260131"},  ; Losartan - Camber
        {ndc: "31722-0701-90", lot: "LOP17041", exp: "260331"},
    ]

    for item in testData {
        gtin := NDCtoGTIN14(item.ndc)
        serial := GenerateSerial()
        scanStr := "01" . gtin . "17" . item.exp . "10" . item.lot . Chr(29) . "21" . serial
        scanStrings.Push(scanStr)
    }

    currentIndex := 0
    UpdateStatus("Generated " . scanStrings.Length . " test scans (real FDA recall data)")
    UpdatePreview()
}

NDCtoGTIN14(ndc) {
    ; Remove dashes
    clean := StrReplace(ndc, "-", "")

    ; Drop first digit (HIPAA padding) to get 10-digit FDA NDC
    if (StrLen(clean) = 11)
        ndc10 := SubStr(clean, 2)
    else
        ndc10 := clean

    ; Build base: indicator(0) + "03" + 10-digit NDC = 13 digits
    base := "003" . ndc10

    ; GS1 Mod-10 check digit
    sum := 0
    Loop 13 {
        digit := Integer(SubStr(base, A_Index, 1))
        weight := (Mod(A_Index, 2) = 1) ? 3 : 1
        sum += digit * weight
    }
    checkDigit := Mod(10 - Mod(sum, 10), 10)

    return base . String(checkDigit)
}

GenerateSerial() {
    chars := "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
    serial := ""
    Loop 12 {
        serial .= SubStr(chars, Random(1, 36), 1)
    }
    return serial
}

TypeScanString(scanStr) {
    global KEYSTROKE_DELAY, SCAN_SUFFIX, USE_RAW_GS

    ; Read current delay setting
    saved := mainGui.Submit(false)
    delay := Integer(saved.KeystrokeDelay)

    ; Type each character with realistic timing
    Loop Parse, scanStr {
        char := A_LoopField
        charCode := Ord(char)

        if (charCode = 29) {
            ; GS separator - send as raw control character
            if (USE_RAW_GS) {
                SendInput("{U+001D}")
            } else {
                ; Fallback: Ctrl+] (common terminal GS encoding)
                SendInput("^]")
            }
        } else {
            SendInput("{Raw}" . char)
        }

        Sleep(delay)
    }

    ; Send suffix (Enter key)
    Sleep(50)
    SendInput(SCAN_SUFFIX)
}

UpdateStatus(msg) {
    global statusText, logEdit
    statusText.Value := "Status: " . msg

    ; Add to log
    timestamp := FormatTime(, "HH:mm:ss")
    currentLog := logEdit.Value
    logEdit.Value := "[" . timestamp . "] " . msg . "`r`n" . currentLog
}

UpdatePreview() {
    global scanStrings, currentIndex, previewEdit, countText

    countText.Value := "Scans: " . scanStrings.Length . " loaded | Position: " . (currentIndex + 1)

    if (scanStrings.Length > 0 && currentIndex < scanStrings.Length) {
        ; Replace GS char with visible placeholder for display
        display := StrReplace(scanStrings[currentIndex + 1], Chr(29), "<GS>")
        previewEdit.Value := display
    } else {
        previewEdit.Value := "(no more scans)"
    }
}

; ---- Hotkeys ----

; F5 = Single scan
F5:: {
    global scanStrings, currentIndex

    if (scanStrings.Length = 0) {
        UpdateStatus("No data loaded! Click 'Load Scan Data' or 'Generate Test Set'")
        return
    }

    if (currentIndex >= scanStrings.Length) {
        UpdateStatus("All scans completed! Reset with F8")
        return
    }

    scanStr := scanStrings[currentIndex + 1]
    currentIndex++

    UpdateStatus("Scanning #" . currentIndex . "...")

    ; Small delay to let user focus target window
    Sleep(200)
    TypeScanString(scanStr)

    UpdateStatus("Scan #" . currentIndex . " sent (" . StrLen(scanStr) . " chars)")
    UpdatePreview()
}

; F6 = Start batch mode
F6:: {
    global batchRunning, scanStrings, currentIndex, SCAN_DELAY

    if (scanStrings.Length = 0) {
        UpdateStatus("No data loaded!")
        return
    }

    saved := mainGui.Submit(false)
    SCAN_DELAY := Integer(saved.BatchDelay)

    batchRunning := true
    UpdateStatus("BATCH MODE STARTED - Press F7 to stop")

    ; Give user time to focus AutoM
    Sleep(2000)

    while (batchRunning && currentIndex < scanStrings.Length) {
        scanStr := scanStrings[currentIndex + 1]
        currentIndex++

        UpdateStatus("Batch: Scanning #" . currentIndex . " of " . scanStrings.Length)
        TypeScanString(scanStr)
        UpdatePreview()

        if (currentIndex < scanStrings.Length && batchRunning)
            Sleep(SCAN_DELAY)
    }

    batchRunning := false
    if (currentIndex >= scanStrings.Length)
        UpdateStatus("Batch complete! All " . scanStrings.Length . " scans sent")
    else
        UpdateStatus("Batch stopped at scan #" . currentIndex)
}

; F7 = Stop batch
F7:: {
    global batchRunning
    batchRunning := false
    UpdateStatus("Batch mode stopped")
}

; F8 = Reset/reload
F8:: {
    global currentIndex
    currentIndex := 0
    UpdateStatus("Reset to beginning")
    UpdatePreview()
}

; F9 = Skip current scan
F9:: {
    global currentIndex, scanStrings
    if (currentIndex < scanStrings.Length) {
        currentIndex++
        UpdateStatus("Skipped to scan #" . (currentIndex + 1))
        UpdatePreview()
    }
}

; ESC = Close
Esc:: {
    global batchRunning
    batchRunning := false
    ExitApp()
}
