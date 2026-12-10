#!/usr/bin/env python3
"""banana-agent Live Studio Server (http://127.0.0.1:8787).

100% local offline OCR default (Tesseract TSV with pixel-measured indentation recovery — zero text-LLM!).
Supports multiple named prototype sessions, live HTML preview serving, and artifact screenshots.
"""
import json
import mimetypes
import os
import re
import subprocess
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = os.path.dirname(os.path.abspath(__file__))
PROTOS_DIR = os.path.join(BASE, "prototypes")
os.makedirs(PROTOS_DIR, exist_ok=True)

sys.path.insert(0, BASE)
import banana_agent as ba
from png_ocr import ocr_png_verbatim

PORT = int(os.environ.get("BANANA_UI_PORT", "8787"))

STATE_LOCK = threading.Lock()
STATE = {
    "running": False,
    "status": "Idle — select a session or type a prompt below",
    "slug": "00-buggy-pricing-fix",
    "ocr_mode": "local",
    "task": "",
    "workspace": os.path.join(BASE, "demo_repo"),
    "out_dir": os.path.join(BASE, "agent_run"),
    "turns": [],
    "term_lines": [],
    "active_turn": 0,
    "preview_url": None,
    "pending_terminal_in_url": None,
}


def slugify(text):
    s = re.sub(r"[^a-z0-9]+", "-", (text or "run").lower()).strip("-")[:32]
    return f"{time.strftime('%H%M%S')}-{s or 'run'}"


def list_sessions():
    out = []
    if os.path.exists(os.path.join(BASE, "agent_run", "session.json")):
        d = json.load(open(os.path.join(BASE, "agent_run", "session.json")))
        out.append({
            "slug": "00-buggy-pricing-fix",
            "title": "00 · Fix buggy pricing.py (5 turns)",
            "turns": len(d.get("turns", [])),
            "task": d.get("task", ""),
            "preview_url": None,
        })
    if os.path.isdir(PROTOS_DIR):
        for name in sorted(os.listdir(PROTOS_DIR)):
            sp = os.path.join(PROTOS_DIR, name, "session.json")
            if os.path.exists(sp):
                d = json.load(open(sp))
                ws = d.get("workspace") or os.path.join(PROTOS_DIR, name, "workspace")
                has_idx = os.path.exists(os.path.join(ws, "index.html"))
                out.append({
                    "slug": name,
                    "title": f"{name} ({len(d.get('turns', []))} turns)",
                    "turns": len(d.get("turns", [])),
                    "task": d.get("task", ""),
                    "preview_url": f"/preview/{urllib.parse.quote(name)}/index.html" if has_idx else None,
                })
    return out


def session_paths(slug):
    if slug == "00-buggy-pricing-fix":
        return os.path.join(BASE, "agent_run"), os.path.join(BASE, "demo_repo")
    out_dir = os.path.join(PROTOS_DIR, slug)
    ws_dir = os.path.join(out_dir, "workspace")
    return out_dir, ws_dir


def load_session(slug):
    out_dir, default_ws = session_paths(slug)
    sess = os.path.join(out_dir, "session.json")
    if not os.path.exists(sess):
        return False
    d = json.load(open(sess))
    ws = d.get("workspace") or default_ws
    turns = []
    term_lines = [
        (f"banana-agent (brain: gemini-nano-banana-3 · ocr: {d.get('ocr_mode', 'local')})", "prompt"),
        (f"workspace: {ws}", "dim"),
        (f"task: {d.get('task', '')}", "out"),
        ("-" * 74, "dim"),
    ]
    latest_preview = None
    for t in d.get("turns", []):
        tn = t["turn"]
        act = t.get("action", {})
        term_lines.append((f"[Turn {tn} PNG -> {t.get('elapsed_s', '?')}s] THOUGHT: {act.get('thought', '')}", "thought"))
        if act.get("type") == "cmd":
            term_lines.append((f"$ {act.get('cmd', '')}", "cmd"))
            rc = t.get("returncode", 0)
            term_lines.append((t.get("output") or "(no output)", "ok" if rc == 0 else "err"))
            term_lines.append((f"[exit {rc}]", "ok" if rc == 0 else "err"))
        elif act.get("type") in ("write", "append"):
            fn = act.get("filename", "file")
            nlines = len((act.get("content") or "").splitlines())
            verb = "Appended to" if act.get("type") == "append" else "Wrote"
            term_lines.append((f"{verb} {fn} ({nlines} lines) directly from NB3 PNG!", "ok"))
        elif act.get("type") == "done":
            term_lines.append((f"DONE: {act.get('message', '')}", "ok"))

        prev_url = t.get("preview_url")
        if prev_url:
            latest_preview = prev_url
        def _rel(p):
            return p if os.path.isabs(p) else os.path.join(BASE, p)

        turns.append({
            "turn": tn,
            "elapsed_s": t.get("elapsed_s"),
            "terminal_in_url": f"/file?path={urllib.parse.quote(_rel(t['terminal_in_png']))}",
            "nb3_out_url": f"/file?path={urllib.parse.quote(_rel(t['nb3_out_png']))}",
            "ocr_text": t.get("ocr_text", ""),
            "action": act,
            "returncode": t.get("returncode"),
            "output": t.get("output", ""),
            "preview_url": prev_url,
            "artifact_images": t.get("artifact_images") or [],
        })

    if not latest_preview and os.path.exists(os.path.join(ws, "index.html")):
        latest_preview = f"/preview/{urllib.parse.quote(slug)}/index.html"

    with STATE_LOCK:
        STATE["slug"] = slug
        STATE["ocr_mode"] = d.get("ocr_mode", "local")
        STATE["task"] = d.get("task", "")
        STATE["workspace"] = ws
        STATE["out_dir"] = out_dir
        STATE["turns"] = turns
        STATE["term_lines"] = term_lines
        STATE["active_turn"] = len(turns) - 1 if turns else 0
        STATE["preview_url"] = latest_preview
        STATE["status"] = f"Loaded {slug} ({len(turns)} PNG turns)"
    return True


def reset_demo_repo():
    ws = os.path.join(BASE, "demo_repo")
    os.makedirs(ws, exist_ok=True)
    with open(os.path.join(ws, "pricing.py"), "w") as f:
        f.write(
            '"""Tiny shopping-cart pricing module (with 2 deliberate bugs for banana-agent to fix)."""\n\n\n'
            'def apply_discount(price, pct):\n'
            '    """Subtract pct percent from price."""\n'
            '    return round(price + price * (pct / 100.0), 2)\n\n\n'
            'def cart_total(items, discount_pct=0):\n'
            '    """items = list of (unit_price, qty) tuples."""\n'
            '    subtotal = 0.0\n'
            '    for unit_price, qty in items:\n'
            '        subtotal += unit_price\n'
            '    return apply_discount(subtotal, discount_pct)\n'
        )
    return ws


def snapshot_pngs(ws):
    res = {}
    if os.path.isdir(ws):
        for fn in os.listdir(ws):
            if fn.lower().endswith((".png", ".jpg", ".jpeg", ".gif")):
                p = os.path.join(ws, fn)
                res[fn] = os.path.getmtime(p)
    return res


def capture_live_preview(slug, out_png):
    """Render the workspace's live index.html in headless Chromium, saving a PNG and returning console errors."""
    py = sys.executable
    code_check = "import playwright"
    if subprocess.run([py, "-c", code_check], capture_output=True).returncode != 0:
        return None, []
    url = f"http://127.0.0.1:{PORT}/preview/{urllib.parse.quote(slug)}/index.html"
    code = (
        "import json, sys\n"
        "from playwright.sync_api import sync_playwright\n"
        "errs = []\n"
        "with sync_playwright() as p:\n"
        "  b = p.chromium.launch(headless=True, args=['--no-sandbox'])\n"
        "  pg = b.new_page(viewport={'width': 900, 'height': 620})\n"
        "  pg.on('console', lambda m: errs.append(m.text) if m.type == 'error' and 'status of 404' not in m.text else None)\n"
        "  pg.on('pageerror', lambda e: errs.append(str(e)))\n"
        "  pg.goto(sys.argv[1], wait_until='load', timeout=10000)\n"
        "  pg.wait_for_timeout(350)\n"
        "  pg.screenshot(path=sys.argv[2])\n"
        "  b.close()\n"
        "print(json.dumps(errs))\n"
    )
    try:
        r = subprocess.run([py, "-c", code, url, out_png], capture_output=True, text=True, timeout=20)
        if r.returncode == 0 and os.path.exists(out_png):
            errs = json.loads(r.stdout.strip() or "[]")
            return out_png, errs
    except Exception:
        pass
    return None, []


def run_agent_thread(task, slug=None, ocr_mode="local", max_turns=12, use_demo_repo=False, continue_slug=None):
    raw_history = []
    start_turn = 1
    if continue_slug:
        slug = continue_slug
        out_dir, workspace = session_paths(slug)
        os.makedirs(out_dir, exist_ok=True)
        os.makedirs(workspace, exist_ok=True)
        sp = os.path.join(out_dir, "session.json")
        if os.path.exists(sp):
            d = json.load(open(sp))
            raw_history = d.get("turns", [])
            start_turn = len(raw_history) + 1
            load_session(slug)
        with STATE_LOCK:
            STATE["running"] = True
            STATE["ocr_mode"] = ocr_mode
            STATE["term_lines"].append(("-" * 74, "dim"))
            STATE["term_lines"].append((f"FOLLOW-UP TASK: {task}", "prompt"))
            STATE["status"] = f"Turn {start_turn}: Sending follow-up screenshot to gemini-nano-banana-3..."
    else:
        if use_demo_repo:
            slug = slug or "00-buggy-pricing-fix-live"
            out_dir = os.path.join(PROTOS_DIR, slug)
            workspace = os.path.join(BASE, "demo_repo")
        else:
            slug = slug or slugify(task)
            out_dir = os.path.join(PROTOS_DIR, slug)
            workspace = os.path.join(out_dir, "workspace")
        os.makedirs(out_dir, exist_ok=True)
        os.makedirs(workspace, exist_ok=True)

        with STATE_LOCK:
            STATE["running"] = True
            STATE["slug"] = slug
            STATE["ocr_mode"] = ocr_mode
            STATE["task"] = task
            STATE["workspace"] = workspace
            STATE["out_dir"] = out_dir
            STATE["turns"] = []
            STATE["active_turn"] = 0
            STATE["preview_url"] = None
            STATE["term_lines"] = [
                (f"banana-agent (brain: gemini-nano-banana-3 · ocr: {ocr_mode})", "prompt"),
                (f"workspace: {workspace}", "dim"),
                (f"task: {task}", "out"),
                ("-" * 74, "dim"),
            ]
            STATE["status"] = "Turn 1: Sending terminal PNG to gemini-nano-banana-3..."

    end_turn = start_turn + max_turns - 1
    try:
        for turn in range(start_turn, end_turn + 1):
            term_png = os.path.join(out_dir, f"turn_{turn}_terminal_in.png")
            nb3_png = os.path.join(out_dir, f"turn_{turn}_nb3_out.png")
            extra_png = None
            if os.path.exists(os.path.join(workspace, "index.html")):
                cand_png = os.path.join(out_dir, f"turn_{turn}_preview_in.png")
                extra_png, b_errs = capture_live_preview(slug, cand_png)
                if b_errs:
                    with STATE_LOCK:
                        for be in b_errs[:3]:
                            STATE["term_lines"].append((f"[BROWSER ERROR] {be}", "err"))
            with STATE_LOCK:
                lines_copy = list(STATE["term_lines"])
            ba.render_terminal_png(lines_copy, term_png)

            with STATE_LOCK:
                STATE["pending_terminal_in_url"] = f"/file?path={urllib.parse.quote(term_png)}&t={int(time.time())}"
                STATE["status"] = f"Turn {turn}/{max_turns}: gemini-nano-banana-3 painting reply PNG..."

            _, elapsed, usage = ba.call_nb3_agent(term_png, task, turn, nb3_png, max_turns=max_turns, extra_image_png=extra_png)

            with STATE_LOCK:
                STATE["status"] = f"Turn {turn}/{max_turns}: OCR ({ocr_mode}) reading PNG ({elapsed}s)..."

            raw_text = ocr_png_verbatim(nb3_png, mode=ocr_mode)
            actions = ba.parse_actions(raw_text)
            action = actions[0]

            t_entry = {
                "turn": turn,
                "elapsed_s": elapsed,
                "terminal_in_url": f"/file?path={urllib.parse.quote(term_png)}",
                "nb3_out_url": f"/file?path={urllib.parse.quote(nb3_png)}",
                "ocr_text": raw_text,
                "action": action,
                "returncode": None,
                "output": "",
                "preview_url": None,
                "artifact_images": [],
            }
            raw_record = {
                "turn": turn,
                "elapsed_s": elapsed,
                "ocr_mode": ocr_mode,
                "terminal_in_png": term_png,
                "nb3_out_png": nb3_png,
                "ocr_text": raw_text,
                "action": action,
                "returncode": None,
                "output": "",
                "preview_url": None,
                "artifact_images": [],
                "usage": usage,
            }

            with STATE_LOCK:
                STATE["term_lines"].append((f"[Turn {turn} PNG -> {elapsed}s] THOUGHT: {action.get('thought', '')}", "thought"))
                STATE["turns"].append(t_entry)
                STATE["active_turn"] = len(STATE["turns"]) - 1

            before_imgs = snapshot_pngs(workspace)
            done_now = False
            outputs = []
            last_rc = None

            for act in actions:
                if act["type"] == "cmd":
                    cmd = act["cmd"]
                    with STATE_LOCK:
                        STATE["status"] = f"Turn {turn}: Running $ {cmd}"
                        STATE["term_lines"].append((f"$ {cmd}", "cmd"))
                    try:
                        proc = subprocess.run(cmd, shell=True, cwd=workspace, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
                        combined = (proc.stdout + proc.stderr).strip()
                        rc = proc.returncode
                    except subprocess.TimeoutExpired:
                        combined = "Command timed out after 60s"
                        rc = 124
                    last_rc = rc
                    outputs.append(combined or "(no output)")
                    after_imgs = snapshot_pngs(workspace)
                    new_imgs = [
                        f"/preview/{urllib.parse.quote(slug)}/{urllib.parse.quote(fn)}?t={int(mt)}"
                        for fn, mt in sorted(after_imgs.items())
                        if fn not in before_imgs or mt > before_imgs[fn]
                    ]
                    if new_imgs:
                        t_entry["artifact_images"] = new_imgs
                        raw_record["artifact_images"] = new_imgs
                    with STATE_LOCK:
                        STATE["term_lines"].append((combined or "(no output)", "ok" if rc == 0 else "err"))
                        STATE["term_lines"].append((f"[exit {rc}]", "ok" if rc == 0 else "err"))

                elif act["type"] in ("write", "append"):
                    fn = os.path.basename(act["filename"])
                    target = os.path.join(workspace, fn)
                    mode = "a" if act["type"] == "append" else "w"
                    with open(target, mode) as f:
                        f.write(act["content"] + "\n")
                    lines_written = act["content"].splitlines()
                    nlines = len(lines_written)
                    verb = "Appended to" if act["type"] == "append" else "Wrote"
                    msg = f"{verb} {fn} ({nlines} lines) directly from NB3 PNG!"
                    v_ok, v_msg = ba.validate_file(target)
                    msg_full = f"{msg}\n[{'AUTO-CHECK OK' if v_ok else 'AUTO-CHECK FAILED'}] {v_msg}" if v_msg else msg
                    outputs.append(msg_full)
                    raw_record["written_file"] = target
                    if fn.lower().endswith((".html", ".css", ".js")) and os.path.exists(os.path.join(workspace, "index.html")):
                        purl = f"/preview/{urllib.parse.quote(slug)}/index.html?t={int(time.time())}"
                        t_entry["preview_url"] = purl
                        raw_record["preview_url"] = purl
                        with STATE_LOCK:
                            STATE["preview_url"] = purl
                    tail = lines_written[-6:]
                    _, ws_errs = ba.validate_workspace(workspace)
                    missing_hints = [e for e in ws_errs if "references missing file" in e]
                    id_errs = [e for e in ws_errs if "getElementById" in e]
                    with STATE_LOCK:
                        STATE["term_lines"].append((msg, "ok"))
                        if v_msg:
                            STATE["term_lines"].append((f"[{'AUTO-CHECK OK' if v_ok else 'AUTO-CHECK FAILED'}] {v_msg}", "ok" if v_ok else "err"))
                        for ie in id_errs:
                            STATE["term_lines"].append((f"[AUTO-CHECK FAILED] {ie} — rewrite {fn} with WRITE!", "err"))
                        for mh in missing_hints:
                            STATE["term_lines"].append((f"[NEXT] {mh}", "thought"))
                        if turn >= max_turns - 2:
                            STATE["term_lines"].append((f"[NOTICE] Only {max_turns - turn} turns left — fix any error with WRITE then DONE!", "thought"))
                        if tail and len(actions) == 1:
                            STATE["term_lines"].append((f"--- tail of {fn} ---", "dim"))
                            for tl in tail:
                                STATE["term_lines"].append((tl, "out"))

                elif act["type"] == "done":
                    ws_ok, ws_errs = ba.validate_workspace(workspace, STATE["task"] or task)
                    if turn == 1 and not any(a.get("type") in ("write", "append", "cmd") for a in actions):
                        ws_ok = False
                        ws_errs = list(ws_errs) + ["Cannot declare DONE on Turn 1 before writing or running anything!"]
                    if not ws_ok:
                        rej = "[REJECTED DONE] Fix these errors before finishing:\n" + "\n".join(" - " + e for e in ws_errs)
                        outputs.append(rej)
                        last_rc = 1
                        with STATE_LOCK:
                            STATE["term_lines"].append((rej, "err"))
                    else:
                        outputs.append(act["message"])
                        if os.path.exists(os.path.join(workspace, "index.html")):
                            purl = f"/preview/{urllib.parse.quote(slug)}/index.html?t={int(time.time())}"
                            t_entry["preview_url"] = purl
                            raw_record["preview_url"] = purl
                            with STATE_LOCK:
                                STATE["preview_url"] = purl
                        with STATE_LOCK:
                            STATE["term_lines"].append((f"DONE: {act['message']}", "ok"))
                            STATE["status"] = f"Done in {turn} turns! ({act['message']})"
                        done_now = True
                        break
                else:
                    with STATE_LOCK:
                        STATE["term_lines"].append(("! Parser could not match CMD/WRITE/APPEND/DONE in PNG", "err"))

            if outputs:
                t_entry["output"] = "\n".join(outputs)
                raw_record["output"] = "\n".join(outputs)
            if last_rc is not None:
                t_entry["returncode"] = last_rc
                raw_record["returncode"] = last_rc
            if len(actions) > 1:
                raw_record["chained_actions"] = len(actions)

            raw_history.append(raw_record)
            with open(os.path.join(out_dir, "session.json"), "w") as f:
                json.dump({"slug": slug, "task": STATE["task"] or task, "workspace": workspace, "ocr_mode": ocr_mode, "turns": raw_history}, f, indent=2)
            if done_now:
                break

        with STATE_LOCK:
            if not STATE["status"].startswith("Done"):
                STATE["status"] = f"Stopped after {len(STATE['turns'])} turns."
    except BaseException as e:
        import traceback
        traceback.print_exc()
        sys.stderr.flush()
        with STATE_LOCK:
            STATE["term_lines"].append((f"ERROR: {e}", "err"))
            STATE["status"] = f"Error: {e}"
    finally:
        with STATE_LOCK:
            STATE["running"] = False
            STATE["pending_terminal_in_url"] = None


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _json(self, obj, code=200):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        if u.path == "/":
            q = urllib.parse.parse_qs(u.query)
            if q.get("session"):
                load_session(q["session"][0])
            st = (q.get("style") or ["dark"])[0]
            fname = {"lighttable": "banana_ui_redesign.html", "light": "banana_ui_minimal.html"}.get(st, "banana_ui_dark.html")
            target = os.path.join(BASE, fname)
            b = open(target, "rb").read()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
        elif u.path == "/api/state":
            with STATE_LOCK:
                payload = {**STATE, "sessions": list_sessions()}
            self._json(payload)
        elif u.path == "/api/sessions":
            self._json({"sessions": list_sessions()})
        elif u.path.startswith("/preview/"):
            rel = urllib.parse.unquote(u.path[len("/preview/"):])
            parts = rel.split("/", 1)
            if len(parts) != 2:
                self.send_error(404); return
            slug, fn = parts
            _, ws = session_paths(slug)
            p = os.path.abspath(os.path.join(ws, fn))
            if not p.startswith(os.path.abspath(ws)) or not os.path.exists(p):
                self.send_error(404); return
            b = open(p, "rb").read()
            mime = mimetypes.guess_type(p)[0] or "application/octet-stream"
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
        elif u.path == "/file":
            q = urllib.parse.parse_qs(u.query)
            p = os.path.abspath((q.get("path") or [""])[0])
            if not p.startswith(BASE) or not os.path.exists(p):
                self.send_error(404); return
            b = open(p, "rb").read()
            mime = mimetypes.guess_type(p)[0] or "application/octet-stream"
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
        else:
            self.send_error(404)

    def do_POST(self):
        u = urllib.parse.urlparse(self.path)
        n = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(n) or b"{}") if n else {}
        if u.path == "/api/reset":
            ws = reset_demo_repo()
            self._json({"ok": True, "message": f"Reset buggy pricing.py in {os.path.basename(ws)} — ready to run!"})
        elif u.path == "/api/load":
            slug = (body.get("slug") or "").strip()
            ok = load_session(slug)
            self._json({"ok": ok}, 200 if ok else 404)
        elif u.path == "/api/run":
            task = (body.get("task") or "").strip()
            if not task:
                self._json({"ok": False, "error": "empty task"}, 400); return
            with STATE_LOCK:
                if STATE["running"]:
                    self._json({"ok": False, "error": "already running"}, 409); return
            slug = (body.get("slug") or "").strip() or None
            continue_slug = (body.get("continue_slug") or "").strip() or None
            ocr_mode = (body.get("ocr_mode") or "local").strip()
            max_turns = int(body.get("max_turns") or 12)
            use_demo_repo = bool(body.get("use_demo_repo", "pricing.py" in task))
            threading.Thread(
                target=run_agent_thread,
                args=(task, slug, ocr_mode, max_turns, use_demo_repo, continue_slug),
                daemon=True,
            ).start()
            self._json({"ok": True, "slug": continue_slug or slug})
        else:
            self.send_error(404)


if __name__ == "__main__":
    if not load_session("01-landing-page"):
        load_session("00-buggy-pricing-fix")
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print(f"banana-agent UI running at http://127.0.0.1:{PORT} (local offline OCR default)", flush=True)
    srv.serve_forever()
