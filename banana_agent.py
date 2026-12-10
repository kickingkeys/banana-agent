#!/usr/bin/env python3
"""banana-agent: A real terminal coding agent whose ONLY brain is an image model (gemini-nano-banana-3),
paired with 100% local offline Tesseract OCR (zero text-LLM API calls anywhere!).

Supports:
  - CMD: <command>
  - WRITE: <filename> ... ENDWRITE
  - APPEND: <filename> ... ENDWRITE  (lets NB3 write multi-part websites/scripts at crisp 30-40 lines per PNG!)
  - DONE: <summary>
"""
import argparse
import base64
import json
import os
import re
import ssl
import subprocess
import sys
import textwrap
import time
import urllib.error
import urllib.request
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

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
from png_ocr import ocr_png_verbatim

if os.path.exists("/etc/ssl/cert.pem"):
    urllib.request.install_opener(
        urllib.request.build_opener(
            urllib.request.HTTPSHandler(
                context=ssl.create_default_context(cafile="/etc/ssl/cert.pem")
            )
        )
    )

NB3_MODEL = "gemini-nano-banana-3"


def get_api_key():
    return os.environ.get("GEMINI_API_KEY")


def load_mono_font(size=20):
    candidates = [
        "/System/Library/Fonts/SFNSMono.ttf",
        "/System/Library/Fonts/Menlo.ttc",
        "/Library/Fonts/SF-Mono-Regular.otf",
        "/System/Library/Fonts/Monaco.ttf",
    ]
    for p in candidates:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()


def render_terminal_png(lines, out_path, title="banana-agent — zsh (gemini-nano-banana-3 + local OCR)"):
    W, H = 1080, 900
    im = Image.new("RGB", (W, H), (22, 22, 22))
    draw = ImageDraw.Draw(im)
    draw.rectangle([0, 0, W, 44], fill=(32, 32, 32))
    draw.line([(0, 44), (W, 44)], fill=(50, 50, 50), width=1)
    for i, col in enumerate([(255, 95, 86), (255, 189, 46), (39, 201, 63)]):
        cx = 24 + i * 22
        draw.ellipse([cx - 6, 16, cx + 6, 28], fill=col)
    font_title = load_mono_font(15)
    font = load_mono_font(17)
    draw.text((100, 13), title, fill=(155, 155, 155), font=font_title)

    wrapped = []
    for text, kind in lines:
        for raw_ln in text.splitlines() or [""]:
            parts = textwrap.wrap(raw_ln, width=82, replace_whitespace=False, drop_whitespace=False) or [""]
            for pt in parts:
                wrapped.append((pt, kind))

    max_visible = 34
    visible = wrapped[-max_visible:]
    y = 60
    colors = {
        "prompt": (110, 231, 183),
        "thought": (250, 204, 105),
        "cmd": (125, 211, 252),
        "ok": (110, 231, 155),
        "err": (252, 129, 129),
        "out": (228, 228, 228),
        "dim": (140, 140, 140),
    }
    for ln, kind in visible:
        draw.text((22, y), ln, fill=colors.get(kind, (228, 228, 228)), font=font)
        y += 24
    im.save(out_path)
    return out_path


def call_nb3_agent(term_png, task, turn, out_png, image_size="2K", max_turns=10, extra_image_png=None):
    api_key = get_api_key()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY not found")

    with open(term_png, "rb") as f:
        b64 = base64.b64encode(f.read()).decode()

    extra_note = (
        "\nThe SECOND attached image is a live browser screenshot of the webpage you have built so far — "
        "inspect it visually to catch any layout, color, or styling issues!"
        if extra_image_png and os.path.exists(extra_image_png)
        else ""
    )

    prompt = (
        "You are an autonomous terminal coding agent running inside a real workspace. "
        "The first attached image is the live terminal screenshot right now." + extra_note + "\n"
        f"USER TASK: {task}\n"
        f"CURRENT TURN: {turn} of {max_turns}\n\n"
        "Respond by generating a PURE FLAT SOLID WHITE (#FFFFFF) PNG IMAGE containing ONLY HUGE, CRYSTAL-CLEAR, "
        "perfectly aligned pure black (#000000) monospace text. NEVER draw dark boxes, code frames, borders, "
        "syntax colors, emojis, or markdown backticks — ONLY plain black monospace text on pure white!\n"
        "You may output ONE action (or chain TWO short actions back-to-back if total lines stay <= 32) using these exact formats:\n\n"
        "FORMAT 1 — Run a shell command:\n"
        "THOUGHT: <1 short sentence>\n"
        "CMD: <single-line bash command>\n\n"
        "FORMAT 2 — Create/overwrite a file cleanly:\n"
        "THOUGHT: <1 short sentence>\n"
        "WRITE: <filename>\n"
        "<exact file contents>\n"
        "ENDWRITE\n\n"
        "FORMAT 3 — Append the next part to an existing file:\n"
        "THOUGHT: <1 short sentence>\n"
        "APPEND: <filename>\n"
        "<exact continuation lines>\n"
        "ENDWRITE\n\n"
        "FORMAT 4 — Only AFTER every file is written AND auto-checks pass:\n"
        "THOUGHT: <1 short sentence>\n"
        "DONE: <short summary of what you built and verified>\n\n"
        "CRITICAL OCR-READABILITY RULES:\n"
        "- Keep EVERY PNG TINY AND CRISP: AT MOST 18-32 SHORT lines (<= 62 chars/line) in HUGE bold monospace so every single character reads 100% cleanly!\n"
        "- Write compact single-line CSS rules when possible (e.g. `body { background: #141414; color: #eee; margin: 0; }`) and make sure CSS classes/IDs match your HTML elements!\n"
        "- For websites or web apps: write self-contained plain CSS + HTML + JS (NO external CDNs, NO emojis) split cleanly across `style.css`, `index.html`, and `app.js`.\n"
        "- CRITICAL JS RULES:\n"
        "  * Prefer double quotes `\"...\"` in JS (no backticks), and avoid `...` right before a closing quote.\n"
        "  * Keep functions clean and flat; verify every `getElementById` matches an `id=\"...\"` in `index.html`.\n"
        "- If `[AUTO-CHECK FAILED]` or `[BROWSER ERROR]` shows you a failing line, console error, or mismatched ID, fix it cleanly with `WRITE: <filename>` (NEVER use `sed -i` on macOS!).\n"
        "- Do NOT waste turns running `ls` or `cat` after a file already passed `[AUTO-CHECK OK]` — move straight to the next file or `DONE:`!\n"
        "- Keep `CMD:` on ONE short single line, and never write fake command output below `CMD:`.\n"
        "- If writing a browser automation script, use headless Playwright (`playwright.sync_api`)."
    )

    parts = [
        {"text": prompt},
        {"inline_data": {"mime_type": "image/png", "data": b64}},
    ]
    if extra_image_png and os.path.exists(extra_image_png):
        with open(extra_image_png, "rb") as ef:
            parts.append({"inline_data": {"mime_type": "image/png", "data": base64.b64encode(ef.read()).decode()}})

    body = {
        "contents": [{"parts": parts}],
        "generationConfig": {
            "responseModalities": ["IMAGE"],
            "imageConfig": {"aspectRatio": "3:4", "imageSize": image_size},
        },
    }
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{NB3_MODEL}:generateContent"
    data = json.dumps(body).encode()
    headers = {"x-goog-api-key": api_key, "Content-Type": "application/json"}

    attempt = 0
    t0 = time.time()
    while True:
        attempt += 1
        try:
            req = urllib.request.Request(url, data=data, headers=headers, method="POST")
            with urllib.request.urlopen(req, timeout=240) as resp:
                res = json.loads(resp.read())
        except urllib.error.HTTPError as e:
            err_body = e.read().decode(errors="replace")[:400]
            print(f"[NB3 attempt {attempt}] HTTP {e.code}: {err_body}", file=sys.stderr, flush=True)
            if e.code in (429, 500, 502, 503, 504):
                time.sleep(min(45, 4 * attempt))
                continue
            raise RuntimeError(f"NB3 HTTP {e.code}: {err_body}")
        except Exception as e:
            print(f"[NB3 attempt {attempt}] transient error: {e}", file=sys.stderr, flush=True)
            time.sleep(min(45, 4 * attempt))
            continue

        elapsed = round(time.time() - t0, 1)
        for cand in res.get("candidates", []):
            for part in cand.get("content", {}).get("parts", []):
                blob = part.get("inlineData") or part.get("inline_data")
                if blob:
                    with open(out_png, "wb") as f:
                        f.write(base64.b64decode(blob["data"]))
                    return out_png, elapsed, res.get("usageMetadata")
        reasons = [c.get("finishReason") for c in res.get("candidates", [])]
        print(f"[NB3 attempt {attempt}] returned no image (reasons={reasons}); retrying...", file=sys.stderr, flush=True)
        time.sleep(min(45, 4 * attempt))


def parse_actions(text):
    """Parse one or more chained actions (WRITE/APPEND/CMD/DONE) from OCR'd PNG text."""
    thought = ""
    m_th = re.search(r"^THOUGHT:\s*(.+?)(?=\n(?:CMD|WRITE|APPEND|DONE):|\Z)", text, re.M | re.S)
    if m_th:
        thought = " ".join(ln.strip() for ln in m_th.group(1).splitlines() if ln.strip())

    actions = []
    pat = re.compile(
        r"^(?P<kind>WRITE|APPEND):\s*(?P<fn>[^\n]+)\n(?P<content>.*?)\nENDWRITE\b"
        r"|^(?P<ckind>CMD):\s*(?P<cmd>[^\n]+)"
        r"|^(?P<dkind>DONE):\s*(?P<done>.+)$",
        re.M | re.S,
    )
    pos = 0
    # Scan sequentially so chained WRITE + WRITE or WRITE + CMD preserve exact order
    while pos < len(text):
        m_w = re.search(r"^(WRITE|APPEND):\s*([^\n]+)\n(.*?)\nENDWRITE\b", text[pos:], re.M | re.S)
        m_c = re.search(r"^CMD:\s*([^\n]+)", text[pos:], re.M)
        m_d = re.search(r"^DONE:\s*(.+)$", text[pos:], re.M | re.S)
        cands = [(m.start(), k, m) for k, m in (("write", m_w), ("cmd", m_c), ("done", m_d)) if m]
        if not cands:
            break
        cands.sort(key=lambda x: x[0])
        _, k, m = cands[0]
        if k == "write":
            actions.append({
                "type": m.group(1).lower(),
                "thought": thought,
                "filename": m.group(2).strip(),
                "content": m.group(3),
            })
            pos += m.end()
        elif k == "cmd":
            actions.append({"type": "cmd", "thought": thought, "cmd": m.group(1).strip()})
            pos += m.end()
        else:
            actions.append({
                "type": "done",
                "thought": thought,
                "message": " ".join(ln.strip() for ln in m.group(1).splitlines() if ln.strip()),
            })
            break
    if not actions:
        return [{"type": "unknown", "thought": thought, "raw": text}]
    return actions


def parse_action(text):
    return parse_actions(text)[0]


def validate_file(path):
    """Run real local syntax/tag checks on .js, .py, .html files. Returns (ok, message)."""
    import shutil
    import tempfile
    from html.parser import HTMLParser

    fn = os.path.basename(path)
    ext = os.path.splitext(fn)[1].lower()
    if ext == ".js":
        if shutil.which("node"):
            r = subprocess.run(["node", "--check", path], capture_output=True, text=True, timeout=15)
            if r.returncode != 0:
                raw_err = (r.stderr or r.stdout).strip()
                err_lines = [l for l in raw_err.splitlines() if l.strip()]
                msg = f"JS syntax error in {fn}: {' | '.join(err_lines[:4])}"
                m_ln = re.search(r":(\d+)\b", err_lines[0] if err_lines else "")
                if m_ln:
                    lineno = int(m_ln.group(1))
                    src_lines = open(path, errors="replace").read().splitlines()
                    lo, hi = max(1, lineno - 1), min(len(src_lines), lineno + 1)
                    ctx = "\n".join(
                        f"{'>' if i == lineno else ' '} L{i}: {src_lines[i - 1]}"
                        for i in range(lo, hi + 1)
                    )
                    msg += "\nOCR read:\n" + ctx
                return False, msg
            return True, f"node --check {fn}: OK"
        return True, f"{fn} saved"
    if ext == ".py":
        r = subprocess.run([sys.executable, "-m", "py_compile", path], capture_output=True, text=True, timeout=15)
        if r.returncode != 0:
            err = (r.stderr or r.stdout).strip().splitlines()[:4]
            return False, f"Python syntax error in {fn}: {' | '.join(err)}"
        return True, f"py_compile {fn}: OK"
    if ext == ".css":
        txt = open(path, errors="replace").read()
        opens = txt.count("{")
        closes = txt.count("}")
        errs = []
        if opens == 0 or closes == 0:
            errs.append(f"no valid CSS blocks (found {opens} '{{', {closes} '}}')")
        elif opens != closes:
            errs.append(f"unbalanced braces ({opens} '{{' vs {closes} '}}')")
        for i, ln in enumerate(txt.splitlines(), 1):
            for m in re.finditer(r":\s*#([0-9a-zA-Z]+)\b", ln):
                hx = m.group(1)
                if not re.fullmatch(r"[0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8}", hx):
                    errs.append(f"L{i} invalid hex color '#{hx}' in: {ln.strip()}")
        if errs:
            return False, f"CSS check failed in {fn}: " + "; ".join(errs[:3])
        return True, f"CSS check {fn}: OK ({opens} rules)"
    if ext == ".html":
        txt = open(path, errors="replace").read()
        errs = []
        if "<html" in txt.lower() and "</html>" not in txt.lower():
            errs.append("missing </html>")
        for tag in ("script", "style", "button", "title"):
            opens = len(re.findall(rf"<{tag}\b[^>]*>", txt, re.I))
            closes = len(re.findall(rf"</{tag}\s*>", txt, re.I))
            if opens != closes:
                errs.append(f"unbalanced <{tag}> ({opens} open, {closes} close)")
        if "/button>" in txt and "</button>" not in txt:
            errs.append("typo '/button>' missing '<'")
        class _AttrCheck(HTMLParser):
            def handle_starttag(self, tag, attrs):
                for k, v in attrs:
                    if v and (">" in v or "\n" in v):
                        errs.append(f"unclosed quote in <{tag} {k}=\"{v[:32]}...\">")
        try:
            _AttrCheck().feed(txt)
        except Exception:
            pass
        # Check inline <script> blocks with node --check
        if shutil.which("node"):
            for i, m in enumerate(re.finditer(r"<script\b(?![^>]*\bsrc=)[^>]*>(.*?)</script>", txt, re.I | re.S), 1):
                code = m.group(1).strip()
                if not code:
                    continue
                with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as tf:
                    tf.write(code)
                    tp = tf.name
                try:
                    r = subprocess.run(["node", "--check", tp], capture_output=True, text=True, timeout=15)
                    if r.returncode != 0:
                        e = (r.stderr or r.stdout).strip().splitlines()[:3]
                        errs.append(f"inline <script #{i}> JS error: {' | '.join(e)}")
                finally:
                    os.unlink(tp)
        if errs:
            return False, f"HTML check failed in {fn}: " + "; ".join(errs)
        return True, f"HTML check {fn}: OK"
    return True, ""


def validate_workspace(ws, task=""):
    """Validate all .html/.css/.js/.py files, linked assets, and task-named outputs before allowing DONE."""
    if not os.path.isdir(ws):
        return False, ["workspace directory does not exist yet"]
    files = [fn for fn in sorted(os.listdir(ws)) if not fn.startswith(".") and os.path.isfile(os.path.join(ws, fn))]
    errs = []
    if not files:
        errs.append("workspace is EMPTY — you have not written any files yet! WRITE the required file first.")
    if task:
        mentioned = set(re.findall(r"\b([a-zA-Z0-9_-]+\.(?:py|png|jpg|html|css|js))\b", task))
        for req_fn in sorted(mentioned):
            if req_fn not in files:
                if req_fn.endswith((".png", ".jpg")):
                    errs.append(f"required output '{req_fn}' does not exist yet — run your script with CMD: to generate it!")
                else:
                    errs.append(f"required file '{req_fn}' does not exist yet — create it with WRITE: {req_fn}!")
    for fn in files:
        p = os.path.join(ws, fn)
        if os.path.splitext(fn)[1].lower() in (".js", ".py", ".html", ".css"):
            ok, msg = validate_file(p)
            if not ok:
                errs.append(msg)
    idx = os.path.join(ws, "index.html")
    if os.path.isfile(idx):
        html_txt = open(idx, errors="replace").read()
        for ref in re.findall(r'(?:src|href)=["\']([^"\'#?]+)["\']', html_txt, re.I):
            if ref.startswith(("http://", "https://", "data:", "mailto:")):
                continue
            if not os.path.exists(os.path.join(ws, os.path.basename(ref))):
                errs.append(f"index.html references missing file '{ref}' — write {os.path.basename(ref)} before DONE!")
        html_ids = sorted(set(re.findall(r'\bid=["\']([^"\']+)["\']', html_txt, re.I)))
        html_id_set = set(html_ids)
        css_p = os.path.join(ws, "style.css")
        css_classes = set(re.findall(r"\.([a-zA-Z_-][a-zA-Z0-9_-]*)", open(css_p, errors="replace").read())) if os.path.isfile(css_p) else set()
        for fn in sorted(os.listdir(ws)):
            if fn.endswith(".js"):
                js_txt = open(os.path.join(ws, fn), errors="replace").read()
                for jid in re.findall(r'getElementById\(["\']([^"\']+)["\']\)', js_txt):
                    if jid not in html_id_set:
                        errs.append(f"{fn} calls getElementById('{jid}') but index.html only has ids: {html_ids}")
                if css_classes:
                    for cls_str in re.findall(r'\.className\s*=\s*["\']([^"\']+)["\']', js_txt):
                        for cls in cls_str.split():
                            if cls and cls not in css_classes:
                                errs.append(f"{fn} sets className='{cls}' but style.css only defines: {sorted(css_classes)[:12]}")
    return len(errs) == 0, errs


def main():
    ap = argparse.ArgumentParser(description="Run banana-agent (Nano Banana 3 + Local Offline OCR)")
    ap.add_argument("--workspace", required=True)
    ap.add_argument("--task", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--max-turns", type=int, default=8)
    ap.add_argument("--ocr", default="local", choices=["local", "flash"])
    args = ap.parse_args()

    ws = os.path.abspath(args.workspace)
    out = os.path.abspath(args.out)
    os.makedirs(ws, exist_ok=True)
    os.makedirs(out, exist_ok=True)

    term_lines = [
        (f"banana-agent (brain: {NB3_MODEL} · ocr: {args.ocr})", "prompt"),
        (f"workspace: {ws}", "dim"),
        (f"task: {args.task}", "out"),
        ("-" * 78, "dim"),
    ]
    history = []
    for turn in range(1, args.max_turns + 1):
        term_png = os.path.join(out, f"turn_{turn}_terminal_in.png")
        nb3_png = os.path.join(out, f"turn_{turn}_nb3_out.png")
        render_terminal_png(term_lines, term_png)

        print(f"[Turn {turn}] Sending terminal PNG -> {NB3_MODEL}...")
        _, elapsed, usage = call_nb3_agent(term_png, args.task, turn, nb3_png)
        raw_text = ocr_png_verbatim(nb3_png, mode=args.ocr)
        action = parse_action(raw_text)
        print(f"  ({elapsed}s) {action['type'].upper()} | {action.get('thought','')}")
        term_lines.append((f"[Turn {turn} PNG -> {elapsed}s] THOUGHT: {action.get('thought', '')}", "thought"))

        step_log = {
            "turn": turn,
            "elapsed_s": elapsed,
            "ocr_mode": args.ocr,
            "terminal_in_png": term_png,
            "nb3_out_png": nb3_png,
            "ocr_text": raw_text,
            "action": action,
            "usage": usage,
        }

        if action["type"] == "cmd":
            cmd = action["cmd"]
            term_lines.append((f"$ {cmd}", "cmd"))
            proc = subprocess.run(cmd, shell=True, cwd=ws, capture_output=True, text=True, timeout=90)
            combined = (proc.stdout + proc.stderr).strip()
            print(combined[:400])
            term_lines.append((combined or "(no output)", "ok" if proc.returncode == 0 else "err"))
            term_lines.append((f"[exit {proc.returncode}]", "ok" if proc.returncode == 0 else "err"))
            step_log["returncode"] = proc.returncode
            step_log["output"] = combined

        elif action["type"] in ("write", "append"):
            fn = os.path.basename(action["filename"])
            target = os.path.join(ws, fn)
            mode = "a" if action["type"] == "append" else "w"
            with open(target, mode) as f:
                f.write(action["content"] + "\n")
            nlines = len(action["content"].splitlines())
            verb = "Appended to" if action["type"] == "append" else "Wrote"
            msg = f"{verb} {fn} ({nlines} lines) from NB3 PNG!"
            print(" ", msg)
            term_lines.append((msg, "ok"))
            step_log["written_file"] = target
            step_log["output"] = msg

        elif action["type"] == "done":
            term_lines.append((f"DONE: {action['message']}", "ok"))
            step_log["output"] = action["message"]
            history.append(step_log)
            break
        else:
            term_lines.append(("! Could not parse CMD/WRITE/APPEND/DONE from PNG", "err"))

        history.append(step_log)

    with open(os.path.join(out, "session.json"), "w") as f:
        json.dump({"task": args.task, "workspace": ws, "ocr_mode": args.ocr, "turns": history}, f, indent=2)
    print(f"Saved session to {out}/session.json")


if __name__ == "__main__":
    main()
