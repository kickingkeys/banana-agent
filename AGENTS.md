# AGENTS.md — Setup Guide for Coding Agents

If a user asks you to set up and run `banana-agent`, follow these exact steps:

1. **Python & Dependencies:**
   - Requires Python 3.10+.
   - Run `pip install -r requirements.txt` (only requires `pillow`).
2. **OCR Prerequisite:**
   - **macOS:** Built-in Apple Vision OCR compiles automatically on first run via `swiftc` (Xcode Command Line Tools). Verify `which swiftc`; if missing, install Tesseract (`brew install tesseract`).
   - **Linux:** Install Tesseract (`sudo apt-get install -y tesseract-ocr` or `pacman -S tesseract`).
   - Optional: `node` on PATH enables automatic `node --check` syntax validation for JS files.
3. **API Key:**
   - Never print or commit `GEMINI_API_KEY`.
   - Create `.env` from `.env.example` and ask the user to add their `GEMINI_API_KEY` (needs access to `gemini-nano-banana-3`).
4. **Start the Web UI:**
   - Run `python3 banana_ui.py` (defaults to `http://127.0.0.1:8787`; override with `BANANA_UI_PORT=8888`).
   - Do **not** trigger paid `POST /api/run` calls without user approval (each Nano Banana 3 2K image turn costs ~$0.06).
5. **Safe Smoke Check (Free):**
   - `curl -s http://127.0.0.1:8787/api/sessions` should return JSON `{"sessions": [...]}`.
   - `python3 -m py_compile banana_agent.py banana_ui.py png_ocr.py` should exit `0`.
