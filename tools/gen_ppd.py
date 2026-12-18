#!/usr/bin/env python3
"""Generate ppd/*.ppd — edit SIZES (T02) or B21_SIZES (B21 Pro) to add your own label formats."""

from pathlib import Path

W = 136.2  # 384 dots @ 203 dpi, in PostScript points
DEFAULT = "Receipt48"
SIZES = [  # (keyword, label, height in mm)
    ("w48h30", "48 x 30 mm", 30),
    ("w48h40", "48 x 40 mm", 40),
    ("w48h50", "48 x 50 mm", 50),
    ("w48h75", "48 x 75 mm", 75),
    ("w48h100", "48 x 100 mm", 100),
    ("w48h150", "48 x 150 mm", 150),
    ("w48h200", "48 x 200 mm", 200),
    ("Receipt48", "Ticket 48 mm (coupe auto)", 297),
]


def pt(mm: float) -> str:
    return f"{mm * 72 / 25.4:.2f}"


def build() -> str:
    L: list[str] = []
    a = L.append
    a('*PPD-Adobe: "4.3"')
    a("*% Phomemo T02 - macOS BLE bridge. macOS renders the page, t02bridge (LaunchAgent)")
    a("*% converts it and sends it over Bluetooth. Raster goes to socket://127.0.0.1:9100.")
    for line in (
        '*FormatVersion: "4.3"', '*FileVersion: "1.0.0"', "*LanguageVersion: English",
        "*LanguageEncoding: ISOLatin1", '*PCFileName: "PHOMT02.PPD"', '*Manufacturer: "Phomemo"',
        '*Product: "(T02)"', '*ModelName: "Phomemo T02"', '*ShortNickName: "Phomemo T02"',
        '*NickName: "Phomemo T02 (BLE bridge)"', '*PSVersion: "(3010.000) 0"', '*LanguageLevel: "3"',
        "*ColorDevice: False", "*DefaultColorSpace: Gray", "*FileSystem: False", '*Throughput: "1"',
        "*LandscapeOrientation: Plus90", "*TTRasterizer: Type42", "*cupsVersion: 2.2",
        "*cupsModelNumber: 0", "*cupsManualCopies: True", "*cupsSNMPSupplies: False",
        '*% "-" = pass-through: CUPS stops at raster and ships it to the backend untouched.',
        '*cupsFilter: "application/vnd.cups-raster 0 -"', "",
    ):
        a(line)

    a("*OpenUI *ColorModel/Color Mode: PickOne")
    a("*OrderDependency: 10 AnySetup *ColorModel")
    a("*DefaultColorModel: Gray")
    a('*ColorModel Gray/Grayscale: "<</cupsColorOrder 0/cupsColorSpace 18/cupsBitsPerColor 8/cupsCompression 0>>setpagedevice"')
    a("*CloseUI: *ColorModel")
    a("")
    a("*OpenUI *Resolution/Resolution: PickOne")
    a("*OrderDependency: 10 AnySetup *Resolution")
    a("*DefaultResolution: 203dpi")
    a('*Resolution 203dpi/203 dpi: "<</HWResolution[203 203]>>setpagedevice"')
    a("*CloseUI: *Resolution")
    a("")

    for kw in ("PageSize", "PageRegion"):
        a(f"*OpenUI *{kw}/Media Size: PickOne")
        a(f"*OrderDependency: 10 AnySetup *{kw}")
        a(f"*Default{kw}: {DEFAULT}")
        for key, name, h in SIZES:
            a(f'*{kw} {key}/{name}: "<</PageSize[{W} {pt(h)}]/ImagingBBox null>>setpagedevice"')
        a(f"*CloseUI: *{kw}")
        a("")
    a(f"*DefaultImageableArea: {DEFAULT}")
    for key, name, h in SIZES:
        a(f'*ImageableArea {key}/{name}: "0 0 {W} {pt(h)}"')
    a("")
    a(f"*DefaultPaperDimension: {DEFAULT}")
    for key, name, h in SIZES:
        a(f'*PaperDimension {key}/{name}: "{W} {pt(h)}"')
    a("")

    a("*VariablePaperSize: True")
    a(f'*MaxMediaWidth: "{W}"')
    a('*MaxMediaHeight: "14400"')
    a("*HWMargins: 0 0 0 0")
    a('*CustomPageSize True: "pop pop pop <</PageSize[5 -2 roll]/ImagingBBox null>>setpagedevice"')
    a(f"*ParamCustomPageSize Width: 1 points 36 {W}")
    a("*ParamCustomPageSize Height: 2 points 36 14400")
    a("*ParamCustomPageSize WidthOffset: 3 points 0 0")
    a("*ParamCustomPageSize HeightOffset: 4 points 0 0")
    a("*ParamCustomPageSize Orientation: 5 int 0 0")
    a("")

    def ui(kw, label, default, choices, slot):
        a(f"*OpenUI *{kw}/{label}: PickOne")
        a(f"*OrderDependency: 20 AnySetup *{kw}")
        a(f"*Default{kw}: {default}")
        for k, lab, v in choices:
            a(f'*{kw} {k}/{lab}: "<</cupsInteger{slot} {v}>>setpagedevice"')
        a(f"*CloseUI: *{kw}")
        a("")

    a("*% Job options travel in the raster header (cupsInteger0-3) - see t02bridge/pipeline.py")
    ui("Density", "Densité", "Normal",
       [("Light", "Clair", 1), ("Normal", "Normal", 2), ("Dark", "Foncé", 3), ("Darkest", "Très foncé", 4)], 0)
    ui("Dither", "Tramage", "Auto",
       [("Auto", "Auto (texte net, photo tramée)", 0), ("Floyd", "Photo - Floyd-Steinberg", 1),
        ("Threshold", "Texte - seuil net", 2), ("Atkinson", "Photo - Atkinson", 3)], 1)
    ui("FeedAfter", "Avance papier en fin de job", "None",
       [("None", "Aucune", 0), ("Feed5", "+5 mm", 40), ("Feed10", "+10 mm", 80), ("Feed15", "+15 mm", 120)], 2)
    ui("TrimBlank", "Couper le blanc en bas", "True",
       [("True", "Oui (économise le papier)", 1), ("False", "Non (taille exacte)", 2)], 3)
    return "\n".join(L) + "\n"


# ---------------------------------------------------------------- NIIMBOT B21 Pro
B21_HEAD_MM = 576 * 25.4 / 300  # 48.8 mm: slightly less than a 50 mm label
B21_DEFAULT = "Label50x30"
B21_SIZES = [  # (width, height) of one label, in mm
    (50, 30), (50, 40), (50, 50), (50, 63), (50, 70), (50, 80), (50, 100),
    (40, 20), (40, 30), (40, 40), (40, 60),
    (30, 15), (30, 20), (30, 30), (30, 40),
    (25, 15), (25, 25), (20, 10), (20, 20),
]


def build_b21pro() -> str:
    L: list[str] = []
    a = L.append
    for line in (
        '*PPD-Adobe: "4.3"',
        "*% NIIMBOT B21 Pro - macOS BLE bridge. Same principle as Phomemo-T02.ppd, on port 9101.",
        '*FormatVersion: "4.3"', '*FileVersion: "1.0.0"', "*LanguageVersion: English",
        "*LanguageEncoding: ISOLatin1", '*PCFileName: "B21PRO.PPD"', '*Manufacturer: "NIIMBOT"',
        '*Product: "(B21 Pro)"', '*ModelName: "NIIMBOT B21 Pro"', '*ShortNickName: "NIIMBOT B21 Pro"',
        '*NickName: "NIIMBOT B21 Pro (BLE bridge)"', '*PSVersion: "(3010.000) 0"', '*LanguageLevel: "3"',
        "*ColorDevice: False", "*DefaultColorSpace: Gray", "*FileSystem: False", '*Throughput: "1"',
        "*LandscapeOrientation: Plus90", "*TTRasterizer: Type42", "*cupsVersion: 2.2",
        "*cupsModelNumber: 0", "*cupsManualCopies: True", "*cupsSNMPSupplies: False",
        '*% "-" = pass-through: CUPS stops at raster and ships it to the backend untouched.',
        '*cupsFilter: "application/vnd.cups-raster 0 -"', "",
        "*OpenUI *ColorModel/Color Mode: PickOne", "*OrderDependency: 10 AnySetup *ColorModel",
        "*DefaultColorModel: Gray",
        '*ColorModel Gray/Grayscale: "<</cupsColorOrder 0/cupsColorSpace 18/cupsBitsPerColor 8/cupsCompression 0>>setpagedevice"',
        "*CloseUI: *ColorModel", "",
        "*OpenUI *Resolution/Resolution: PickOne", "*OrderDependency: 10 AnySetup *Resolution",
        "*DefaultResolution: 300dpi",
        '*Resolution 300dpi/300 dpi: "<</HWResolution[300 300]>>setpagedevice"',
        "*CloseUI: *Resolution", "",
    ):
        a(line)

    sizes = [(f"Label{w}x{h}", f"{w} x {h} mm", w, h) for w, h in B21_SIZES]
    for kw in ("PageSize", "PageRegion"):
        a(f"*OpenUI *{kw}/Media Size: PickOne")
        a(f"*OrderDependency: 10 AnySetup *{kw}")
        a(f"*Default{kw}: {B21_DEFAULT}")
        for key, name, w, h in sizes:
            a(f'*{kw} {key}/{name}: "<</PageSize[{pt(w)} {pt(h)}]/ImagingBBox null>>setpagedevice"')
        a(f"*CloseUI: *{kw}")
        a("")
    a(f"*DefaultImageableArea: {B21_DEFAULT}")
    for key, name, w, h in sizes:
        side = max(0.0, (w - B21_HEAD_MM) / 2)  # what the head can't reach on wide labels
        a(f'*ImageableArea {key}/{name}: "{pt(side)} 0 {pt(w - side)} {pt(h)}"')
    a("")
    a(f"*DefaultPaperDimension: {B21_DEFAULT}")
    for key, name, w, h in sizes:
        a(f'*PaperDimension {key}/{name}: "{pt(w)} {pt(h)}"')
    a("")
    a("*VariablePaperSize: True")
    a(f'*MaxMediaWidth: "{pt(50)}"')
    a(f'*MaxMediaHeight: "{pt(170)}"')
    a("*HWMargins: 0 0 0 0")
    a('*CustomPageSize True: "pop pop pop <</PageSize[5 -2 roll]/ImagingBBox null>>setpagedevice"')
    a(f"*ParamCustomPageSize Width: 1 points {pt(20)} {pt(50)}")
    a(f"*ParamCustomPageSize Height: 2 points {pt(10)} {pt(170)}")
    a("*ParamCustomPageSize WidthOffset: 3 points 0 0")
    a("*ParamCustomPageSize HeightOffset: 4 points 0 0")
    a("*ParamCustomPageSize Orientation: 5 int 0 0")
    a("")

    def ui(kw, label, default, choices, slot):
        a(f"*OpenUI *{kw}/{label}: PickOne")
        a(f"*OrderDependency: 20 AnySetup *{kw}")
        a(f"*Default{kw}: {default}")
        for k, lab, v in choices:
            a(f'*{kw} {k}/{lab}: "<</cupsInteger{slot} {v}>>setpagedevice"')
        a(f"*CloseUI: *{kw}")
        a("")

    a("*% Job options travel in the raster header (cupsInteger0-2) - see t02bridge/pipeline.py")
    ui("Density", "Densité", "Normal",
       [("Lightest", "Très clair", 1), ("Light", "Clair", 2), ("Normal", "Normal", 3),
        ("Dark", "Foncé", 4), ("Darkest", "Très foncé", 5)], 0)
    ui("Dither", "Tramage", "Auto",
       [("Auto", "Auto (texte net, photo tramée)", 0), ("Floyd", "Photo - Floyd-Steinberg", 1),
        ("Threshold", "Texte - seuil net", 2), ("Atkinson", "Photo - Atkinson", 3)], 1)
    ui("LabelType", "Type d'étiquettes", "Gaps",
       [("Gaps", "Avec espaces (courant)", 1), ("BlackMark", "Marque noire au dos", 2),
        ("Continuous", "Continu", 3), ("Transparent", "Transparent", 5)], 2)
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    folder = Path(__file__).resolve().parent.parent / "ppd"
    for name, text in (("Phomemo-T02.ppd", build()), ("NIIMBOT-B21-Pro.ppd", build_b21pro())):
        (folder / name).write_text(text, encoding="latin-1")
        print(f"wrote {folder / name}")
