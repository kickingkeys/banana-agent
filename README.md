# banana-agent

A coding agent whose only brain is an image model.

Nano Banana 3 (`gemini-nano-banana-3`) cannot reply with text, only with pictures. So each turn:

1. We send it a screenshot of the terminal (and, for websites, a screenshot of the page so far).
2. It replies with a white PNG that has text painted on it: a one-line `THOUGHT:` and one action.
3. A reader transcribes the picture. We run the action for real.
4. Automatic checks run (syntax, linked files). Their output lands in the terminal.
5. We screenshot the terminal again and repeat until the checks pass and it paints `DONE:`.

There is no chat history. The terminal screenshot is the model's memory.

## The four actions it can paint

```
CMD: <one shell command>
WRITE: <filename> ... ENDWRITE
APPEND: <filename> ... ENDWRITE
DONE: <summary>      (only accepted after the checks pass)
```

The full prompt is in `banana_agent.py` (`call_nb3_agent`).

## Demos (recorded sessions are in `prototypes/`)

| Demo | Turns | Live |
|---|---|---|
| A landing page | 5 | https://banana-agent-site.narreddi-surya.workers.dev |
| A web audio synth | 15 | https://banana-synth.narreddi-surya.workers.dev |
| Writing HELLO WORLD on tldraw.com with a browser script | 10 | `prototypes/03-tldraw-hello/workspace/tldraw_hello.png` |

Each session folder has, per turn, the terminal screenshot that was sent (`turn_N_terminal_in.png`), the picture the model painted (`turn_N_nb3_out.png`), and a `session.json` log.

## Run it

Needs Python 3, Pillow, and a Gemini API key.

```bash
export GEMINI_API_KEY=...
python3 banana_ui.py          # chat UI on http://127.0.0.1:8787
```

Open `http://127.0.0.1:8787/?replay` to replay a recorded session without calling the model.

Command line:

```bash
bash reset_demo_repo.sh
python3 banana_agent.py --workspace ./demo_repo \
  --task "Run the unit tests, fix the bugs in pricing.py, and verify all 4 tests pass." \
  --out ./agent_run_live
```

## Reading the pictures

`png_ocr.py` has two readers:

- `local`: offline OCR (Apple Vision or Tesseract). Fine for short commands; it drops characters on dense code.
- `flash`: Gemini Flash at temperature 0, used only to transcribe the picture word for word. The three demos above used this one.

## Rough edges

- Built in a day — feel free to hack on it and open PRs.
- For browser automation tasks (`03-tldraw-hello`) or live webpage preview feedback, install Playwright (`pip install playwright && playwright install chromium`).
- Includes `AGENTS.md` so you can hand setup straight to Claude Code, Codex, or Cursor.
