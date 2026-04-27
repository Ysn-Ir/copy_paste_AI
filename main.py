"""
ClipboardAI — Multi-Mode Global Hotkey Clipboard AI Assistant
==============================================================
Each mode has its own hotkey and system prompt, configurable in config.json.
Web-search-enabled modes (lc_solution, lc_hint) query DuckDuckGo first and
inject the top results as context before calling the AI — giving it live,
real-world solutions for maximum accuracy.

Default hotkeys
---------------
  Ctrl+Alt+Space  -> Explain      (plain-language explanation)
  Ctrl+Alt+C      -> Code         (write production-ready code)
  Ctrl+Alt+F      -> Fix          (debug & fix code)
  Ctrl+Alt+H      -> LC Hint      (LeetCode/HackerRank hints, no spoilers)
  Ctrl+Alt+S      -> LC Solution  (full optimal solution + web search)
  Ctrl+Alt+T      -> Translate    (to English, or specify target)
  Ctrl+Alt+Z      -> Undo         (restore previous clipboard)

Config : config.json  (hot-reloaded on every keypress — no restart needed)
API key: .env
Log    : log.txt
"""

# ── Standard Library ──────────────────────────────────────────────────────────
import json
import logging
import os
import threading
import time
from datetime import datetime
from pathlib import Path

# ── Third-party ───────────────────────────────────────────────────────────────
import pyperclip
import requests
from dotenv import load_dotenv
from pynput import keyboard

# ── Desktop notifications ─────────────────────────────────────────────────────
try:
    from plyer import notification as _plyer_notif

    def notify(title: str, message: str) -> None:
        try:
            _plyer_notif.notify(title=title, message=message,
                                app_name="ClipboardAI", timeout=4)
        except Exception:
            print(f"[{title}] {message}")

except ImportError:
    try:
        from win10toast import ToastNotifier
        _toaster = ToastNotifier()

        def notify(title: str, message: str) -> None:  # type: ignore[misc]
            try:
                _toaster.show_toast(title, message, duration=4, threaded=True)
            except Exception:
                print(f"[{title}] {message}")
    except ImportError:
        def notify(title: str, message: str) -> None:  # type: ignore[misc]
            print(f"[NOTIFY] {title}: {message}")

# ─────────────────────────────────────────────────────────────────────────────
# 1.  Paths & Config  (hot-reloaded every keypress — edits take effect live)
# ─────────────────────────────────────────────────────────────────────────────
BASE_DIR = Path(__file__).parent.resolve()
load_dotenv(BASE_DIR / ".env")

_config_path = BASE_DIR / "config.json"


def load_config() -> dict:
    """Read config.json fresh on every call."""
    if not _config_path.exists():
        raise FileNotFoundError(f"config.json not found at {_config_path}")
    with _config_path.open("r", encoding="utf-8") as f:
        return json.load(f)


# ─────────────────────────────────────────────────────────────────────────────
# 2.  Logging
# ─────────────────────────────────────────────────────────────────────────────
_initial_cfg = load_config()
LOG_PATH = BASE_DIR / _initial_cfg.get("log_file", "log.txt")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[
        logging.FileHandler(LOG_PATH, encoding="utf-8"),
        logging.StreamHandler(),
    ],
)
log = logging.getLogger("ClipboardAI")

# ─────────────────────────────────────────────────────────────────────────────
# 3.  Web Search  (DuckDuckGo — no API key needed)
# ─────────────────────────────────────────────────────────────────────────────

def web_search(query: str, max_results: int = 5,
               sites: list | None = None) -> str:
    """
    Search DuckDuckGo and return the top results as a formatted string
    ready to be injected as context into the AI prompt.

    Args:
        query       : raw search query (first 120 chars of clipboard + suffix)
        max_results : number of results to fetch
        sites       : optional list of domains to restrict search to
                      e.g. ['neetcode.io', 'github.com']
    Returns:
        Multi-line string with title, URL, and snippet for each result.
        Returns empty string on failure (search errors are non-fatal).
    """
    # Try new package name first (ddgs), fall back to old name
    try:
        from ddgs import DDGS
    except ImportError:
        try:
            from duckduckgo_search import DDGS
        except ImportError:
            log.warning("ddgs not installed — skipping web search. "
                        "Run: pip install ddgs")
            return ""

    # Build query: add site names as hints (DDG's site: filter is unreliable via API)
    if sites:
        site_hints = " ".join(sites[:3])  # mention top domains as search bias
        full_query = f"{query} {site_hints}"
    else:
        full_query = query

    log.info("Web search: %s", full_query[:100])
    try:
        results = []
        with DDGS() as ddgs:
            for r in ddgs.text(full_query, max_results=max_results):
                results.append(r)

        if not results:
            log.info("Web search returned no results.")
            return ""

        lines = ["\n=== WEB SEARCH RESULTS (use as context) ==="]
        for i, r in enumerate(results, 1):
            title   = r.get("title", "No title")
            href    = r.get("href",  "")
            snippet = r.get("body",  "").strip()[:600]  # cap snippet length
            lines.append(f"\n[{i}] {title}\n    URL: {href}\n    {snippet}")
        lines.append("\n=== END OF SEARCH RESULTS ===\n")
        context = "\n".join(lines)
        log.info("Web search: fetched %d results (%d chars of context).",
                 len(results), len(context))
        return context

    except Exception as exc:
        log.warning("Web search failed (non-fatal): %s", exc)
        return ""


def build_search_query(user_text: str, suffix: str) -> str:
    """
    Build a clean search query from the clipboard text.
    Uses only the first 120 chars so the query stays focused.
    """
    # Take just the first line or first 120 chars — whichever is shorter
    first_part = user_text.strip().split("\n")[0][:120].strip()
    return f"{first_part} {suffix}".strip()

# ─────────────────────────────────────────────────────────────────────────────
# 4.  AI Backend Implementations
# ─────────────────────────────────────────────────────────────────────────────

def call_gemini(user_text: str, system_prompt: str, cfg: dict) -> str:
    """Google Gemini via google-genai SDK. Requires GEMINI_API_KEY."""
    try:
        from google import genai
        from google.genai import types
        from google.genai.errors import ClientError
    except ImportError:
        raise RuntimeError("Run: pip install google-genai")

    api_key = os.getenv("GEMINI_API_KEY", "")
    if not api_key:
        raise ValueError("GEMINI_API_KEY missing from .env")

    client = genai.Client(api_key=api_key)
    primary  = cfg.get("model", "gemini-2.0-flash")
    fallback = "gemini-2.0-flash-lite"
    models_to_try = [primary] + ([fallback] if primary != fallback else [])

    last_err = None
    for model_name in models_to_try:
        try:
            log.info("Sending to Gemini (%s) ...", model_name)
            resp = client.models.generate_content(
                model=model_name,
                contents=user_text,
                config=types.GenerateContentConfig(system_instruction=system_prompt),
            )
            return resp.text.strip()
        except ClientError as e:
            if "429" in str(e) or "RESOURCE_EXHAUSTED" in str(e):
                log.warning("Gemini '%s' quota exhausted — trying next ...", model_name)
                last_err = e
            else:
                raise
    raise last_err


def call_groq(user_text: str, system_prompt: str, cfg: dict) -> str:
    """Groq via groq SDK. Requires GROQ_API_KEY."""
    try:
        from groq import Groq
    except ImportError:
        raise RuntimeError("Run: pip install groq")

    api_key = os.getenv("GROQ_API_KEY", "")
    if not api_key:
        raise ValueError("GROQ_API_KEY missing from .env")

    model_name = cfg.get("model", "llama-3.3-70b-versatile")
    log.info("Sending to Groq (%s) ...", model_name)
    client = Groq(api_key=api_key)
    completion = client.chat.completions.create(
        model=model_name,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user",   "content": user_text},
        ],
        timeout=cfg.get("timeout_seconds", 20),
    )
    return completion.choices[0].message.content.strip()


def call_openai_compatible(user_text: str, system_prompt: str, cfg: dict) -> str:
    """Generic OpenAI-compatible endpoint. Requires OPENAI_API_KEY."""
    api_key  = os.getenv("OPENAI_API_KEY", "ollama")
    base_url = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")
    model    = cfg.get("model", "gpt-4o-mini")
    log.info("Sending to OpenAI-compatible (%s) ...", model)
    resp = requests.post(
        f"{base_url}/chat/completions",
        headers={"Authorization": f"Bearer {api_key}",
                 "Content-Type": "application/json"},
        json={"model": model,
              "messages": [{"role": "system", "content": system_prompt},
                           {"role": "user",   "content": user_text}]},
        timeout=cfg.get("timeout_seconds", 20),
    )
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]["content"].strip()


BACKENDS = {
    "gemini": call_gemini,
    "groq":   call_groq,
    "openai": call_openai_compatible,
}


def ask_ai(user_text: str, system_prompt: str) -> str:
    """
    Dispatch to configured backend, falling back through all backends on error.
    Config is reloaded fresh every call — edits take effect immediately.
    """
    cfg     = load_config()
    primary = cfg.get("backend", "groq").lower()
    order   = [primary] + [b for b in BACKENDS if b != primary]

    last_err = None
    for name in order:
        fn = BACKENDS.get(name)
        if not fn:
            continue
        try:
            return fn(user_text, system_prompt, cfg)
        except Exception as exc:
            log.warning("Backend '%s' failed: %s — trying next ...", name, exc)
            last_err = exc

    raise RuntimeError(f"All AI backends failed. Last error: {last_err}")

# ─────────────────────────────────────────────────────────────────────────────
# 5.  Clipboard helpers
# ─────────────────────────────────────────────────────────────────────────────
_previous_clipboard: str = ""


def get_clipboard() -> str:
    try:
        return pyperclip.paste() or ""
    except Exception as exc:
        log.error("Failed to read clipboard: %s", exc)
        return ""


def set_clipboard(text: str) -> None:
    try:
        pyperclip.copy(text)
    except Exception as exc:
        log.error("Failed to write clipboard: %s", exc)

# ─────────────────────────────────────────────────────────────────────────────
# 6.  Core pipeline — one thread per hotkey press
# ─────────────────────────────────────────────────────────────────────────────
_processing_lock = threading.Lock()


def process_clipboard(mode_label: str, mode_cfg: dict) -> None:
    """
    Full pipeline for a given mode:
      1.  Read clipboard
      2.  (if web_search enabled) Search DuckDuckGo and inject results as context
      3.  Notify user: "mode — Sending..."
      4.  Call AI with mode-specific system prompt + search context
      5.  Write answer to clipboard
      6.  Notify user: "Done!"
      7.  Append to log.txt
    """
    if not _processing_lock.acquire(blocking=False):
        log.info("Already processing — ignoring duplicate hotkey press.")
        return

    try:
        global _previous_clipboard

        # 1. Read clipboard
        user_text = get_clipboard()
        if not user_text.strip():
            notify("ClipboardAI", "Clipboard is empty — nothing to send.")
            log.warning("Hotkey pressed but clipboard is empty.")
            return

        log.info("[%s] Clipboard captured (%d chars).", mode_label, len(user_text))
        _previous_clipboard = user_text

        system_prompt = mode_cfg.get("prompt", "Answer concisely.")

        # 2. Web search (optional, per-mode)
        search_context = ""
        if mode_cfg.get("web_search", False):
            notify(f"ClipboardAI — {mode_label}", "Searching the web...")
            suffix       = mode_cfg.get("search_suffix", "solution")
            sites        = mode_cfg.get("search_sites", None)
            max_results  = mode_cfg.get("search_results", 5)
            search_query = build_search_query(user_text, suffix)
            search_context = web_search(search_query, max_results, sites)

        # 3. Notify
        notify(f"ClipboardAI — {mode_label}", "Sending to AI...")

        # 4. Build final prompt: original text + search context
        full_user_text = user_text
        if search_context:
            full_user_text = (
                f"{user_text}\n\n"
                f"{search_context}\n\n"
                "Using the above search results as context, give the best answer."
            )

        # 5. Call AI (retry once on timeout)
        start = time.time()
        ai_answer = ""
        for attempt in range(1, 3):
            try:
                ai_answer = ask_ai(full_user_text, system_prompt)
                break
            except requests.exceptions.Timeout:
                log.warning("Attempt %d timed out. %s",
                            attempt, "Retrying..." if attempt == 1 else "Giving up.")
                if attempt == 2:
                    notify(f"ClipboardAI — {mode_label}", "Timed out after 2 attempts.")
                    return
            except Exception as exc:
                log.error("AI call failed: %s", exc)
                notify(f"ClipboardAI — {mode_label}", f"Error: {exc}")
                return

        elapsed = time.time() - start
        log.info("[%s] Response in %.2f s (%d chars).", mode_label, elapsed, len(ai_answer))

        # 6. Write to clipboard and notify
        set_clipboard(ai_answer)
        notify(f"ClipboardAI — {mode_label}", "Done — answer copied!")

        # 7. Log
        _log_entry(mode_label, user_text, search_context, ai_answer, elapsed)

    finally:
        _processing_lock.release()


def restore_clipboard() -> None:
    """Undo hotkey — restore previous clipboard content."""
    global _previous_clipboard
    if not _previous_clipboard:
        notify("ClipboardAI", "Nothing to undo — no previous clipboard stored.")
        return
    set_clipboard(_previous_clipboard)
    notify("ClipboardAI Undo", "Previous clipboard restored!")
    log.info("Clipboard restored (%d chars).", len(_previous_clipboard))
    _previous_clipboard = ""


def _log_entry(mode: str, query: str, search_ctx: str,
               response: str, elapsed: float) -> None:
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    sep = "-" * 60
    searched = "(web search included)" if search_ctx else "(no web search)"
    entry = (
        f"\n{sep}\n"
        f"[{timestamp}]  MODE: {mode}  {searched}  ({elapsed:.2f}s)\n"
        f"-- QUERY --\n{query}\n"
        f"-- RESPONSE --\n{response}\n"
    )
    try:
        with LOG_PATH.open("a", encoding="utf-8") as f:
            f.write(entry)
    except Exception as exc:
        log.error("Failed to write log: %s", exc)

# ─────────────────────────────────────────────────────────────────────────────
# 7.  Hotkey registration
# ─────────────────────────────────────────────────────────────────────────────

def _parse_hotkey(combo: str) -> str:
    """'ctrl+alt+space' -> '<ctrl>+<alt>+<space>' (pynput format)"""
    parts = []
    for part in combo.lower().split("+"):
        part = part.strip()
        parts.append(part if len(part) == 1 else f"<{part}>")
    return "+".join(parts)


def build_hotkey_map(cfg: dict) -> dict:
    """Build the pynput GlobalHotKeys map from the modes config."""
    hotkey_map: dict = {}
    modes: dict = cfg.get("modes", {})

    for mode_name, mode_cfg in modes.items():
        raw_hotkey  = mode_cfg.get("hotkey", "")
        mode_label  = mode_cfg.get("label", mode_name)
        web_enabled = mode_cfg.get("web_search", False)

        if not raw_hotkey:
            log.warning("Mode '%s' has no hotkey — skipping.", mode_name)
            continue

        pynput_key = _parse_hotkey(raw_hotkey)
        web_tag    = " [+web]" if web_enabled else ""

        # Capture loop variables
        def make_callback(label=mode_label, mcfg=mode_cfg):
            def _callback():
                threading.Thread(
                    target=process_clipboard,
                    args=(label, mcfg),
                    daemon=True,
                ).start()
            return _callback

        hotkey_map[pynput_key] = make_callback()
        log.info("  %-30s -> %s%s", pynput_key, mode_label, web_tag)

    # Undo hotkey
    undo_raw = cfg.get("hotkey_undo", "ctrl+alt+z")
    undo_key = _parse_hotkey(undo_raw)
    hotkey_map[undo_key] = lambda: threading.Thread(
        target=restore_clipboard, daemon=True).start()
    log.info("  %-30s -> Undo", undo_key)

    return hotkey_map

# ─────────────────────────────────────────────────────────────────────────────
# 8.  Startup banner
# ─────────────────────────────────────────────────────────────────────────────

def print_banner(cfg: dict) -> None:
    import sys
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass

    modes = cfg.get("modes", {})
    w     = 66
    line  = "=" * w
    print()
    print(line)
    print("  ClipboardAI  --  Multi-Mode AI Assistant  (with Web Search)")
    print(line)
    print(f"  {'HOTKEY':<24} {'MODE':<16} {'WEB':<5} DESCRIPTION")
    print("-" * w)
    for mode_name, mcfg in modes.items():
        hk   = mcfg.get("hotkey", "?")
        lbl  = mcfg.get("label", mode_name)
        ws   = "[+web]" if mcfg.get("web_search") else "     "
        desc = mcfg.get("description", "")[:22]
        print(f"  {hk:<24} {lbl:<16} {ws:<5} {desc}")
    undo_hk = cfg.get("hotkey_undo", "ctrl+alt+z")
    print(f"  {undo_hk:<24} {'Undo':<16} {'     ':<5} Restore previous clipboard")
    print(line)
    print(f"  Backend : {cfg.get('backend','?')}   Model : {cfg.get('model','?')}")
    print(line)
    print("  Press Ctrl+C to quit")
    print(line)
    print()

# ─────────────────────────────────────────────────────────────────────────────
# 9.  Entry point
# ─────────────────────────────────────────────────────────────────────────────

def start_listener() -> None:
    cfg = load_config()
    print_banner(cfg)
    log.info("Building hotkey map ...")
    hotkey_map = build_hotkey_map(cfg)
    log.info("Listening for hotkeys ...")
    with keyboard.GlobalHotKeys(hotkey_map) as listener:
        listener.join()


if __name__ == "__main__":
    start_listener()
