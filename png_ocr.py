#!/usr/bin/env python3
"""100% local offline PNG OCR for banana-agent (zero LLM API calls by default).

Default (`mode="local"`):
  - On macOS: uses Apple's built-in offline Vision framework (`VNRecognizeTextRequest`,
    `recognitionLevel = .accurate`, `usesLanguageCorrection = false`), compiled once to a tiny
    local binary in /tmp with same-row fragment merging and pixel-measured indentation recovery.
  - On Linux / non-macOS (or if swiftc is unavailable): falls back to local Tesseract TSV
    with tight ink crop + 2x upscale + pixel-measured indentation recovery.

Optional (`mode="flash"`):
  - Gemini 2.5 Flash OCR (temp=0), kept strictly as an opt-in flag.
"""
import base64
import json
import os
import platform
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import urllib.request
from PIL import Image, ImageOps


def _load_dotenv():
    env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    if not os.path.exists(env_path):
        return
    for raw in open(env_path):
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))

_load_dotenv()

if os.path.exists("/etc/ssl/cert.pem"):
    urllib.request.install_opener(
        urllib.request.build_opener(
            urllib.request.HTTPSHandler(
                context=ssl.create_default_context(cafile="/etc/ssl/cert.pem")
            )
        )
    )

VISION_BIN = "/tmp/banana_vision_ocr_v2"
VISION_SWIFT = r'''
import Foundation
import Vision
import AppKit

guard CommandLine.arguments.count > 1 else { exit(2) }
let path = CommandLine.arguments[1]
guard let img = NSImage(contentsOfFile: path),
      let tiff = img.tiffRepresentation,
      let rep = NSBitmapImageRep(data: tiff),
      let cg = rep.cgImage else {
    fputs("Failed to load image\n", stderr)
    exit(1)
}

let req = VNRecognizeTextRequest()
req.recognitionLevel = .accurate
req.usesLanguageCorrection = false
req.recognitionLanguages = ["en-US"]
let handler = VNImageRequestHandler(cgImage: cg, options: [:])
try handler.perform([req])

struct Frag {
    let yTop: CGFloat
    let xMin: CGFloat
    let xMax: CGFloat
    let h: CGFloat
    let text: String
}

var frags: [Frag] = []
var charWidths: [CGFloat] = []
var heights: [CGFloat] = []

for o in (req.results ?? []) {
    guard let top = o.topCandidates(1).first else { continue }
    let s = top.string
    if s.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty { continue }
    let b = o.boundingBox
    frags.append(Frag(yTop: 1.0 - b.midY, xMin: b.minX, xMax: b.maxX, h: b.height, text: s))
    heights.append(b.height)
    if s.count >= 4 {
        charWidths.append(b.width / CGFloat(s.count))
    }
}

if frags.isEmpty { exit(0) }
heights.sort()
charWidths.sort()
let medH = heights[heights.count / 2]
let medCW = charWidths.isEmpty ? 0.01 : charWidths[charWidths.count / 2]

// Cluster fragments on the same visual line
frags.sort { $0.yTop < $1.yTop }
var rows: [[Frag]] = []
for f in frags {
    if var last = rows.last {
        let avgY = last.map { $0.yTop }.reduce(0, +) / CGFloat(last.count)
        if abs(f.yTop - avgY) < max(medH * 0.48, 0.006) {
            last.append(f)
            rows[rows.count - 1] = last
            continue
        }
    }
    rows.append([f])
}

let minX = rows.compactMap { $0.map { $0.xMin }.min() }.min() ?? 0
var outLines: [String] = []
for row in rows {
    let sorted = row.sorted { $0.xMin < $1.xMin }
    let leftX = sorted[0].xMin
    let indent = max(0, Int(round((leftX - minX) / max(medCW, 0.002))))
    var line = String(repeating: " ", count: min(indent, 24))
    var prevMaxX: CGFloat? = nil
    for f in sorted {
        if let pm = prevMaxX {
            let gap = f.xMin - pm
            let spaces = max(1, Int(round(gap / max(medCW, 0.002))))
            line += String(repeating: " ", count: min(spaces, 6))
        }
        line += f.text
        prevMaxX = f.xMax
    }
    outLines.append(line)
}
print(outLines.joined(separator: "\n"))
'''


def _ensure_vision_bin():
    if platform.system() != "Darwin":
        return None
    if os.path.exists(VISION_BIN) and os.access(VISION_BIN, os.X_OK):
        return VISION_BIN
    if not shutil.which("swiftc"):
        return None
    src = "/tmp/banana_vision_ocr_v2.swift"
    with open(src, "w") as f:
        f.write(VISION_SWIFT)
    r = subprocess.run(
        ["swiftc", "-O", src, "-o", VISION_BIN],
        capture_output=True, text=True, timeout=60,
    )
    return VISION_BIN if r.returncode == 0 else None


def _normalize_ocr_text(text):
    # Normalize common typographic punctuation substituted by offline OCR engines
    reps = {
        "\u201c": '"', "\u201d": '"',
        "\u2018": "'", "\u2019": "'",
        "\u2039": "<", "\u203a": ">",
        "\u00ab": "<<", "\u00bb": ">>",
        "\u2013": "-", "\u2014": "-",
        "\u00d8": "0", "\u00f8": "0",
        "\u00a0": " ",
        "\r\n": "\n", "\r": "\n",
    }
    for k, v in reps.items():
        text = text.replace(k, v)
    # Deterministic code-OCR punctuation fixes (zero AI):
    # 1. <!DOCTYPE html> misread as <.DOCTYPE or <! DOCTYPE
    text = re.sub(r"<\s*[.!]\s*DOCTYPE\b", "<!DOCTYPE", text, flags=re.I)
    # 2. Missing '<' before closing HTML tags: >/script>, Turn/button>, text/p>
    text = re.sub(
        r"(?<!<)/(script|style|button|div|span|main|header|footer|section|head|body|html|title|pre|code|p|h[1-6]|a|ul|li)>",
        r"</\1>",
        text,
        flags=re.I,
    )
    # 3. Bullet read instead of CSS class dot at line start: "• card {" -> ".card {"
    text = re.sub(r"^(\s*)[•·]\s*([a-zA-Z_-])", r"\1.\2", text, flags=re.M)
    # 4. Space inserted after CSS class dot or pseudo-root at line start: ": root {" -> ":root {", ". card {" -> ".card {"
    text = re.sub(r"^(\s*):\s+root\b", r"\1:root", text, flags=re.M)
    text = re.sub(r"^(\s*)\.\s+([a-zA-Z_-][a-zA-Z0-9_-]*\s*\{)", r"\1.\2", text, flags=re.M)
    # 5. CSS heading selector 'hl {' -> 'h1 {' and '1' misread as 'l' inside 3/6-char hex colors (#lalala -> #1a1a1a)
    text = re.sub(r"^(\s*)hl(\s*\{)", r"\1h1\2", text, flags=re.M)
    text = re.sub(
        r"#([0-9a-fA-Fl]{3}|[0-9a-fA-Fl]{6})\b",
        lambda m: "#" + m.group(1).replace("l", "1"),
        text,
    )
    # 6. Stray horizontal space after dot in JS member calls: "btn. addEventListener" -> "btn.addEventListener"
    text = re.sub(r"\b([a-zA-Z_$][a-zA-Z0-9_$]*)\.[ \t]+([a-zA-Z_$][a-zA-Z0-9_$]*)", r"\1.\2", text)
    # 7. Lone "1;" closing a multi-line array -> "];"
    text = re.sub(r"^(\s*)1;\s*$", r"\1];", text, flags=re.M)
    # 8. "1s " at start of a CMD line -> "ls "
    text = re.sub(r"^(CMD:\s*)1s(?=\s|$)", r"\1ls", text, flags=re.M)
    return text.strip()


def ocr_png_vision(png_path):
    vbin = _ensure_vision_bin()
    if not vbin:
        return None
    r = subprocess.run([vbin, png_path], capture_output=True, text=True, timeout=30)
    if r.returncode != 0:
        return None
    return _normalize_ocr_text(r.stdout)


def ocr_png_tesseract(png_path):
    """100% local offline Tesseract OCR with pixel-measured leading indentation recovery."""
    im = Image.open(png_path).convert("L")
    inv = ImageOps.invert(im)
    bbox = inv.point(lambda p: 255 if p > 25 else 0).getbbox()
    if bbox:
        pad = 36
        x0 = max(0, bbox[0] - pad)
        y0 = max(0, bbox[1] - pad)
        x1 = min(im.width, bbox[2] + pad)
        y1 = min(im.height, bbox[3] + pad)
        im = im.crop((x0, y0, x1, y1))

    scale = 2 if im.width < 2200 else 1
    if scale > 1:
        im = im.resize((im.width * scale, im.height * scale), Image.Resampling.BICUBIC)

    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
        tmp_png = tf.name
    try:
        im.save(tmp_png)
        proc = subprocess.run(
            ["tesseract", tmp_png, "stdout", "--oem", "3", "--psm", "6", "-l", "eng", "tsv"],
            capture_output=True, text=True, timeout=60,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"tesseract failed: {proc.stderr.strip()}")
    finally:
        if os.path.exists(tmp_png):
            os.unlink(tmp_png)

    lines = {}
    order = []
    char_widths = []
    for row in proc.stdout.splitlines()[1:]:
        cols = row.split("\t")
        if len(cols) < 12:
            continue
        level, text = cols[0], cols[11]
        if level != "5" or not text.strip():
            continue
        key = (int(cols[2]), int(cols[3]), int(cols[4]))
        left, width = int(cols[6]), int(cols[8])
        if key not in lines:
            lines[key] = []
            order.append(key)
        lines[key].append((left, width, text))
        if len(text) >= 2 and width > 0:
            char_widths.append(width / len(text))

    if not order:
        return ""

    char_widths.sort()
    char_w = char_widths[len(char_widths) // 2] if char_widths else 18.0
    lefts = [min(w[0] for w in lines[k]) for k in order]
    base_left = min(lefts)

    out_lines = []
    for k in order:
        words = sorted(lines[k], key=lambda w: w[0])
        first_left = words[0][0]
        indent_chars = max(0, int(round((first_left - base_left) / max(char_w, 1.0))))
        if indent_chars == 1:
            indent_chars = 0
        line_str = " " * indent_chars
        prev_right = None
        for left, width, text in words:
            if prev_right is not None:
                gap_px = left - prev_right
                spaces = max(1, int(round(gap_px / max(char_w, 1.0))))
                line_str += " " * min(spaces, 8)
            line_str += text
            prev_right = left + width
        out_lines.append(line_str)

    return _normalize_ocr_text("\n".join(out_lines))


def ocr_png_local(png_path):
    """Best available 100% local offline OCR: Apple Vision on macOS, Tesseract elsewhere."""
    if platform.system() == "Darwin":
        res = ocr_png_vision(png_path)
        if res is not None:
            return res
    return ocr_png_tesseract(png_path)


def ocr_png_flash(png_path):
    """Optional cloud OCR fallback (Gemini 2.5 Flash at temp=0) — only if explicitly enabled."""
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY not found for flash OCR")
    with open(png_path, "rb") as f:
        b64 = base64.b64encode(f.read()).decode()
    body = {
        "contents": [{
            "parts": [
                {"text": "Transcribe EVERY SINGLE character, space, indentation, and line break in this image VERBATIM. Output ONLY the exact text from the image. Do not wrap in markdown fences. Do not fix or explain anything."},
                {"inline_data": {"mime_type": "image/png", "data": b64}},
            ]
        }],
        "generationConfig": {"temperature": 0},
    }
    url = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent"
    req = urllib.request.Request(
        url, data=json.dumps(body).encode(),
        headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=120) as r:
        res = json.loads(r.read())
    txt = "".join(p.get("text", "") for p in res["candidates"][0]["content"]["parts"])
    txt = txt.strip()
    if txt.startswith("```"):
        txt = "\n".join(txt.splitlines()[1:])
    if txt.endswith("```"):
        txt = "\n".join(txt.splitlines()[:-1])
    return txt.strip()


def ocr_png_verbatim(png_path, mode=None):
    mode = (mode or os.environ.get("BANANA_OCR_MODE", "local")).lower()
    if mode == "flash":
        return ocr_png_flash(png_path)
    if mode == "tesseract":
        return ocr_png_tesseract(png_path)
    return ocr_png_local(png_path)


if __name__ == "__main__":
    mode = "local"
    args = sys.argv[1:]
    if "--flash" in args:
        mode = "flash"
        args.remove("--flash")
    if "--tesseract" in args:
        mode = "tesseract"
        args.remove("--tesseract")
    print(ocr_png_verbatim(args[0], mode=mode))
