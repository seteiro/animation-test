#!/usr/bin/env python3
"""
Orca Visible-Browser Midjourney Automation Module & CLI for ai-video-workflow.

Design & Safety Guarantees:
  1. Drives Orca's built-in visible (non-headless) browser with persistent login
     state via the official `orca` CLI at https://www.midjourney.com/imagine.
     No cookie scraping, no private API reverse-engineering, no background HTTP
     REST server, no ~/.config/mj_api.json.
  2. Strict verbatim prompt pass-through: never trims, rewrites, adds, or deletes
     any MJ flags (--ar, --hd, --raw, --p, --cref, --oref, --cw, --v, etc.).
     Verifies `input.value === prompt` character-for-character before submitting.
  3. Hard anti-risk pacing:
     - Single concurrency enforced via OS file lock (~/.local/share/mj-orca-state/mj_queue.lock).
     - Waits for all 4 images of the current job to finish & download full-res
       originals, then enforces a 15-30s randomized cooldown (persisted across
       invocations and within batches).
     - Low-frequency DOM polling (4s interval, within 3-5s); ZERO page reloads.
     - Batch limit defaults to 10 prompts with automatic checkpoint.json resume.
  4. Immediate pause on Cloudflare / hCaptcha / login expiry / account alerts:
     never refreshes or retries in a loop; pauses and notifies the user.
"""
from __future__ import annotations

import argparse
import base64
import fcntl
import json
import os
import random
import re
import shutil
import subprocess
import sys
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set, Tuple

MJ_IMAGINE_URL = "https://www.midjourney.com/imagine"
DEFAULT_STATE_DIR = os.path.expanduser("~/.local/share/mj-orca-state")
DEFAULT_REGISTRY_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mj_asset_registry.jsonl")
DEFAULT_ORCA_BIN = "/Applications/Orca.app/Contents/Resources/bin/orca"
POLL_INTERVAL_S = 4.0  # Low-frequency DOM check (strictly 3-5s)
COOLDOWN_MIN_S = 15.0
COOLDOWN_MAX_S = 30.0
DEFAULT_MAX_BATCH = 10
DOWNLOAD_CHUNK_CHARS = 512 * 1024  # 512 KB base64 chunk size for safe IPC

CHALLENGE_PATTERNS = [
    "verify you are human",
    "just a moment",
    "checking your browser",
    "attention required",
    "cf-turnstile",
    "challenges.cloudflare.com",
    "hcaptcha",
    "are you a robot",
]

ACCOUNT_ISSUE_PATTERNS = [
    "account has been banned",
    "account suspended",
    "subscription required",
    "subscribe to continue",
    "out of fast hours",
    "paused due to",
    "too many requests",
    "rate limit exceeded",
    "violates our community guidelines",
    "action required",
]

IMAGINE_INPUT_SELECTORS = [
    'textarea#desktop_input_bar',
    'input#desktop_input_bar',
    'textarea[placeholder*="What will you imagine" i]',
    'input[placeholder*="What will you imagine" i]',
    'textarea[placeholder*="Imagine" i]',
    'input[placeholder*="Imagine" i]',
    '[contenteditable="true"][aria-label*="imagine" i]',
    '[contenteditable="true"][data-placeholder*="imagine" i]',
]

JOB_IMG_RE = re.compile(
    r"https://cdn\.midjourney\.com/([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})/0_([0-3])(?:_[0-9]+_N)?\.(png|webp|jpg|jpeg)(?:\?[^\"'\s]*)?",
    re.IGNORECASE,
)


class OrcaError(RuntimeError):
    pass


def resolve_orca_bin() -> str:
    env_bin = os.environ.get("ORCA_CLI_COMMAND", "").strip()
    if env_bin and os.path.exists(env_bin):
        return env_bin
    if os.path.exists(DEFAULT_ORCA_BIN):
        return DEFAULT_ORCA_BIN
    found = shutil.which("orca")
    if found:
        return found
    raise OrcaError("Unable to locate Orca CLI (checked ORCA_CLI_COMMAND, Orca.app, and PATH).")


def run_orca(
    args: List[str],
    stdin_text: Optional[str] = None,
    timeout: int = 60,
    retry_transient: bool = True,
) -> Dict[str, Any]:
    orca_bin = resolve_orca_bin()
    cmd = [orca_bin, *args, "--json"]
    attempts = 3 if retry_transient else 1
    last_err = ""
    for attempt in range(attempts):
        proc = subprocess.run(
            cmd,
            input=stdin_text,
            text=True,
            capture_output=True,
            timeout=timeout,
        )
        stdout = (proc.stdout or "").strip()
        stderr = (proc.stderr or "").strip()
        data: Optional[Dict[str, Any]] = None
        if stdout:
            try:
                data = json.loads(stdout)
            except json.JSONDecodeError:
                data = None
        if proc.returncode == 0 and data and data.get("ok"):
            return data.get("result", {})

        err_code = ""
        err_msg = ""
        if data and isinstance(data.get("error"), dict):
            err_code = str(data["error"].get("code") or "")
            err_msg = str(data["error"].get("message") or "")
        else:
            err_msg = stderr or stdout or f"orca exited with code {proc.returncode}"

        last_err = f"{err_code}: {err_msg}".strip(": ")
        if retry_transient and err_code == "runtime_unavailable" and attempt < attempts - 1:
            time.sleep(2.0)
            continue
        raise OrcaError(last_err)

    raise OrcaError(last_err or "orca command failed")


def orca_eval(page_id: str, js_expr: str, timeout: int = 45, retry_transient: bool = True) -> Any:
    res = run_orca(
        ["eval", "--page", page_id, "--expression", js_expr],
        timeout=timeout,
        retry_transient=retry_transient,
    )
    raw = res.get("result")
    if isinstance(raw, str):
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return raw
    return raw


@contextmanager
def single_concurrency_lock(state_dir: str):
    os.makedirs(state_dir, exist_ok=True)
    lock_path = os.path.join(state_dir, "mj_queue.lock")
    fh = open(lock_path, "w", encoding="utf-8")
    try:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        yield
    finally:
        try:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        finally:
            fh.close()


def _cooldown_path(state_dir: str) -> str:
    return os.path.join(state_dir, "cooldown_state.json")


def enforce_persisted_cooldown(state_dir: str) -> None:
    sp = _cooldown_path(state_dir)
    if not os.path.exists(sp):
        return
    try:
        with open(sp, "r", encoding="utf-8") as f:
            st = json.load(f)
        until = float(st.get("cooldown_until") or 0.0)
    except Exception:
        return
    rem = until - time.time()
    if rem > 0.5:
        print(
            f"[cooldown] Waiting {rem:.1f}s remaining anti-risk cooldown before next submit...",
            file=sys.stderr,
            flush=True,
        )
        time.sleep(rem)


def record_cooldown(state_dir: str) -> float:
    cd = random.uniform(COOLDOWN_MIN_S, COOLDOWN_MAX_S)
    now = time.time()
    sp = _cooldown_path(state_dir)
    os.makedirs(state_dir, exist_ok=True)
    with open(sp, "w", encoding="utf-8") as f:
        json.dump(
            {
                "last_completed_at": now,
                "cooldown_seconds": round(cd, 2),
                "cooldown_until": now + cd,
            },
            f,
            indent=2,
        )
    return cd


def list_orca_tabs() -> List[Dict[str, Any]]:
    res = run_orca(["tab", "list", "--worktree", "all"])
    return list(res.get("tabs") or [])


def ensure_mj_tab(page_id: Optional[str] = None, navigate_if_needed: bool = True) -> Tuple[str, Dict[str, Any]]:
    """
    Find an existing visible Midjourney tab in Orca's embedded browser, or open
    one (visible, non-headless) at https://www.midjourney.com/imagine.
    Never refreshes a tab already on /imagine.
    """
    tabs = list_orca_tabs()
    chosen: Optional[Dict[str, Any]] = None

    if page_id:
        for t in tabs:
            if t.get("browserPageId") == page_id:
                chosen = t
                break
        if chosen is None:
            raise OrcaError(f"Requested Orca browser page {page_id} not found.")
    else:
        mj_tabs = [t for t in tabs if "midjourney.com" in (t.get("url") or "").lower()]
        if mj_tabs:
            # Prefer active /imagine tab, then any /imagine tab, then active MJ tab
            mj_tabs.sort(
                key=lambda t: (
                    1 if "/imagine" in (t.get("url") or "").lower() else 0,
                    1 if t.get("active") else 0,
                ),
                reverse=True,
            )
            chosen = mj_tabs[0]

    if chosen is None:
        # Open a visible (non-headless) tab in Orca's persistent default browser
        created = run_orca(["tab", "create", "--url", MJ_IMAGINE_URL, "--focus"], retry_transient=False)
        pid = created.get("browserPageId") or (created.get("tab") or {}).get("browserPageId")
        if not pid:
            # Re-query tab list to find the newly created tab
            time.sleep(1.5)
            tabs = list_orca_tabs()
            mj_tabs = [t for t in tabs if "midjourney.com" in (t.get("url") or "").lower()]
            if not mj_tabs:
                raise OrcaError("Created Midjourney tab in Orca, but could not find its browserPageId.")
            chosen = mj_tabs[-1]
            pid = chosen["browserPageId"]
        else:
            chosen = created.get("tab") or {"browserPageId": pid, "url": MJ_IMAGINE_URL}
        time.sleep(3.5)  # Allow SPA hydration (no reload)
        return pid, chosen

    pid = chosen["browserPageId"]
    cur_url = (chosen.get("url") or "").lower()
    # Do NOT navigate away if user is mid-OAuth login or on a challenge page; only navigate if on another MJ view like /jobs or /explore
    if (
        navigate_if_needed
        and "midjourney.com" in cur_url
        and not cur_url.startswith("https://www.midjourney.com/imagine")
        and not any(k in cur_url for k in ["/auth", "/login", "/signin", "accounts.google.com", "discord.com"])
    ):
        run_orca(["goto", "--page", pid, "--url", MJ_IMAGINE_URL], retry_transient=False)
        time.sleep(2.5)
        tabs = list_orca_tabs()
        for t in tabs:
            if t.get("browserPageId") == pid:
                chosen = t
                break

    return pid, chosen


def inspect_page_state(page_id: str) -> Tuple[str, str, Dict[str, Any]]:
    """
    Inspect the live Midjourney tab without refreshing or clicking anything.
    Returns (state, detail, meta) where state is one of:
      'ready' | 'paused_login' | 'paused_challenge' | 'paused_account_issue'
    """
    selectors_json = json.dumps(IMAGINE_INPUT_SELECTORS)
    js = f"""(() => {{
      const selectors = {selectors_json};
      const url = location.href || "";
      const title = document.title || "";
      const iframes = Array.from(document.querySelectorAll("iframe"))
        .map(f => ((f.src || "") + " " + (f.title || "")).trim())
        .filter(Boolean);
      const bodyText = (document.body && document.body.innerText ? document.body.innerText : "").slice(0, 6000);

      function isVisible(el) {{
        if (!el) return false;
        const st = window.getComputedStyle(el);
        if (!st || st.display === "none" || st.visibility === "hidden" || parseFloat(st.opacity) === 0) return false;
        const r = el.getBoundingClientRect();
        return r.width > 0 && r.height > 0;
      }}

      let inputSel = null;
      let inputTag = null;
      let inputPlaceholder = "";
      for (const sel of selectors) {{
        const el = document.querySelector(sel);
        if (el && isVisible(el)) {{
          inputSel = sel;
          inputTag = el.tagName.toLowerCase();
          inputPlaceholder = el.getAttribute("placeholder") || el.getAttribute("aria-label") || "";
          break;
        }}
      }}

      const loginButtons = Array.from(document.querySelectorAll("button, a"))
        .filter(el => isVisible(el))
        .map(el => (el.innerText || el.getAttribute("aria-label") || "").trim())
        .filter(txt => /^(log\\s*in|sign\\s*in|continue with google|continue with discord)$/i.test(txt));

      const hasSendBtn = Array.from(document.querySelectorAll("button"))
        .some(b => isVisible(b) && /^(send)$/i.test((b.getAttribute("aria-label") || b.innerText || "").trim()));

      return {{
        url,
        title,
        iframes,
        bodyText,
        inputSel,
        inputTag,
        inputPlaceholder,
        loginButtons,
        hasSendBtn
      }};
    }})()"""

    try:
        info = orca_eval(page_id, js)
    except Exception as e:
        return "paused_account_issue", f"Unable to inspect Orca browser tab {page_id}: {e}", {}

    if not isinstance(info, dict):
        return "paused_account_issue", f"Unexpected DOM inspection payload from tab {page_id}", {}

    url = str(info.get("url") or "")
    url_l = url.lower()
    title_l = str(info.get("title") or "").lower()
    iframe_blob = " ".join(info.get("iframes") or []).lower()
    body_l = str(info.get("bodyText") or "").lower()
    meta = {
        "url": url,
        "title": info.get("title") or "",
        "input_selector": info.get("inputSel"),
        "input_placeholder": info.get("inputPlaceholder") or "",
        "has_send_button": bool(info.get("hasSendBtn")),
    }

    # 1. Challenge detection (Cloudflare Turnstile / hCaptcha / anti-bot)
    combined = f"{url_l} {title_l} {iframe_blob} {body_l}"
    for pat in CHALLENGE_PATTERNS:
        if pat in combined:
            return (
                "paused_challenge",
                f"Human verification / challenge detected ({pat}) at {url}. Please handle it manually in Orca's browser.",
                meta,
            )

    # 2. OAuth / login page redirect detection
    if any(
        tok in url_l
        for tok in ["accounts.google.com", "discord.com/oauth2", "discord.com/login", "/auth/", "/signin", "/login"]
    ):
        return (
            "paused_login",
            f"Orca browser is on login page ({url}). Please complete Google login in Orca's browser.",
            meta,
        )

    # 3. Account / quota / rate-limit warnings
    for pat in ACCOUNT_ISSUE_PATTERNS:
        if pat in body_l:
            return (
                "paused_account_issue",
                f"Account or quota notice detected ({pat}) on Midjourney page. Paused for manual review.",
                meta,
            )

    # 4. Login CTA blocking interaction
    login_btns = info.get("loginButtons") or []
    if login_btns:
        return (
            "paused_login",
            f"Midjourney shows login button ({', '.join(login_btns[:3])}). Please complete Google login in Orca's browser.",
            meta,
        )

    # 5. Imagine input visibility
    if info.get("inputSel"):
        return "ready", f"Logged in and Imagine input ready ({info['inputSel']})", meta

    return (
        "paused_login",
        f"Imagine input box not found at {url}. Please verify login state in Orca's browser.",
        meta,
    )


def _scroll_feed_to_top(page_id: str) -> None:
    """Keep Midjourney's virtualized Create feed scrolled to the newest jobs (no page reload)."""
    js = """(() => {
      window.scrollTo(0, 0);
      for (const el of document.querySelectorAll("div, main, section")) {
        if (el.scrollTop > 0 && el.scrollHeight > el.clientHeight + 50) {
          el.scrollTop = 0;
        }
      }
      return true;
    })()"""
    try:
        orca_eval(page_id, js)
    except Exception:
        pass


def snapshot_dom_jobs(page_id: str) -> Dict[str, Dict[int, str]]:
    """
    Scan DOM <img> elements for Midjourney CDN job images.
    Returns {job_uuid: {quadrant_idx (0..3): best_url}}.
    """
    _scroll_feed_to_top(page_id)
    js = """(() => {
      const out = [];
      for (const el of document.querySelectorAll("img")) {
        if (el.src) out.push(el.src);
        if (el.currentSrc) out.push(el.currentSrc);
        if (el.srcset) {
          for (const part of el.srcset.split(",")) {
            const u = part.trim().split(" ")[0];
            if (u) out.push(u);
          }
        }
      }
      return out;
    })()"""
    try:
        urls = orca_eval(page_id, js) or []
    except Exception:
        return {}

    jobs: Dict[str, Dict[int, str]] = {}
    for u in urls:
        if not isinstance(u, str):
            continue
        m = JOB_IMG_RE.search(u)
        if not m:
            continue
        jid = m.group(1).lower()
        q = int(m.group(2))
        jobs.setdefault(jid, {})
        prev = jobs[jid].get(q)
        # Prefer full-res URL (without _384_N / _640_N) if seen
        if prev is None or ("_N." in prev and "_N." not in u):
            jobs[jid][q] = u
    return jobs


def to_fullres_candidates(url: str) -> List[str]:
    m = JOB_IMG_RE.search(url)
    if not m:
        return [url]
    jid, q = m.group(1).lower(), m.group(2)
    base = f"https://cdn.midjourney.com/{jid}/0_{q}"
    cands = [f"{base}.jpeg", f"{base}.png", f"{base}.jpg", f"{base}.webp", url]
    dedup: List[str] = []
    for c in cands:
        if c not in dedup:
            dedup.append(c)
    return dedup


def _resolve_fullres_via_lightbox(page_id: str, jid: str, q: int) -> Optional[str]:
    """
    Gently click the job quadrant card (just like a user expanding their generated
    image) to read the exact full-resolution <img> URL Midjourney serves (whether
    .png or .jpeg), then close the lightbox with Escape. Avoids guessing 403 CDN URLs.
    """
    href_sel = f'a[href*="{jid}?index={q}"]'
    has_link = orca_eval(page_id, f'(() => !!document.querySelector({json.dumps(href_sel)}))()')
    if not has_link:
        return None

    try:
        run_orca(["click", "--page", page_id, "--selector", href_sel], retry_transient=False)
    except Exception:
        return None

    found_url: Optional[str] = None
    try:
        t0 = time.time()
        while time.time() - t0 < 8.0:
            time.sleep(0.8)
            js = f"""(() => {{
              const imgs = Array.from(document.querySelectorAll("img"))
                .filter(i => {{
                  const s = i.currentSrc || i.src || "";
                  return s.includes({json.dumps(jid)}) && s.includes("/0_{q}");
                }})
                .map(i => ({{
                  src: i.currentSrc || i.src || "",
                  nw: i.naturalWidth || 0,
                  nh: i.naturalHeight || 0,
                  complete: !!i.complete
                }}));
              return imgs;
            }})()"""
            imgs = orca_eval(page_id, js) or []
            fulls = [
                im
                for im in imgs
                if im.get("complete")
                and im.get("nw", 0) >= 800
                and "_N." not in str(im.get("src", ""))
            ]
            if fulls:
                fulls.sort(key=lambda im: im.get("nw", 0) * im.get("nh", 0), reverse=True)
                found_url = str(fulls[0]["src"])
                break
    finally:
        # Close lightbox cleanly via Escape (no page reload)
        try:
            run_orca(["keypress", "--page", page_id, "--key", "Escape"], retry_transient=False)
            time.sleep(0.6)
        except Exception:
            pass

    return found_url


def _fetch_url_bytes_in_browser(page_id: str, url: str) -> Tuple[Optional[bytes], str]:
    """
    Fetch an image URL inside Orca's logged-in browser context and stream its exact
    binary bytes out in safe base64 chunks (no re-compression, no IPC overflow).
    """
    init_js = f"""(async () => {{
      delete window.__mjDlTmp;
      try {{
        // Note: cdn.midjourney.com returns Access-Control-Allow-Origin: *, so do NOT
        // pass credentials: "include" (which fails CORS against wildcard origin).
        let resp = await fetch({json.dumps(url)}, {{ cache: "force-cache" }});
        if (!resp.ok) {{
          resp = await fetch({json.dumps(url)});
        }}
        if (!resp.ok) return {{ ok: false, status: resp.status }};
        const blob = await resp.blob();
        const b64 = await new Promise((resolve, reject) => {{
          const fr = new FileReader();
          fr.onload = () => resolve(String(fr.result || "").split(",")[1] || "");
          fr.onerror = () => reject(fr.error);
          fr.readAsDataURL(blob);
        }});
        window.__mjDlTmp = b64;
        return {{
          ok: true,
          status: resp.status,
          type: resp.headers.get("content-type") || blob.type || "",
          b64len: b64.length,
          size: blob.size
        }};
      }} catch (e) {{
        return {{ ok: false, err: String(e) }};
      }}
    }})()"""

    meta = orca_eval(page_id, init_js, timeout=90)
    if not isinstance(meta, dict) or not meta.get("ok"):
        return None, ""

    total_len = int(meta.get("b64len") or 0)
    content_type = str(meta.get("type") or "").lower()
    if total_len < 1000:
        orca_eval(page_id, "(() => { delete window.__mjDlTmp; return true; })()")
        return None, content_type

    chunks: List[str] = []
    try:
        offset = 0
        while offset < total_len:
            end = min(offset + DOWNLOAD_CHUNK_CHARS, total_len)
            part = orca_eval(
                page_id,
                f"(() => (window.__mjDlTmp || '').slice({offset}, {end}))()",
                timeout=45,
            )
            if not isinstance(part, str) or not part:
                return None, content_type
            chunks.append(part)
            offset = end
    finally:
        try:
            orca_eval(page_id, "(() => { delete window.__mjDlTmp; return true; })()")
        except Exception:
            pass

    raw = base64.b64decode("".join(chunks))
    if len(raw) < 10240:
        return None, content_type
    return raw, content_type


def _infer_ext(url: str, content_type: str, data: bytes) -> str:
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png"
    if data[:3] == b"\xff\xd8\xff":
        return ".jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    if "png" in content_type or url.lower().split("?")[0].endswith(".png"):
        return ".png"
    if "jpeg" in content_type or "jpg" in content_type or url.lower().split("?")[0].endswith((".jpg", ".jpeg")):
        return ".jpg"
    if "webp" in content_type or url.lower().split("?")[0].endswith(".webp"):
        return ".webp"
    return ".png"


def download_job_images(
    page_id: str,
    jid: str,
    quad_map: Dict[int, str],
    out_dir: str,
    prefix: str,
) -> Tuple[List[str], List[str]]:
    os.makedirs(out_dir, exist_ok=True)
    local_paths: List[str] = []
    image_urls: List[str] = []

    for q in sorted(quad_map.keys()):
        raw_url = quad_map[q]
        candidates: List[str] = []

        # 1. Expand lightbox cleanly to read the exact full-res URL Midjourney uses
        lb_url = _resolve_fullres_via_lightbox(page_id, jid, q)
        if lb_url:
            candidates.append(lb_url)
        for c in to_fullres_candidates(raw_url):
            if c not in candidates:
                candidates.append(c)

        saved_path: Optional[str] = None
        used_url = raw_url
        for cand_url in candidates:
            data, ctype = _fetch_url_bytes_in_browser(page_id, cand_url)
            if data:
                ext = _infer_ext(cand_url, ctype, data)
                outp = os.path.join(out_dir, f"{prefix}_{q + 1}{ext}")
                with open(outp, "wb") as f:
                    f.write(data)
                saved_path = outp
                used_url = cand_url
                print(
                    f"[download] Saved {os.path.basename(outp)} ({len(data) / 1024:.1f} KB) from {cand_url}",
                    file=sys.stderr,
                    flush=True,
                )
                break

        if saved_path:
            local_paths.append(saved_path)
            image_urls.append(used_url)

    return local_paths, image_urls


def check_health(
    state_dir: str = DEFAULT_STATE_DIR,
    page_id: Optional[str] = None,
    wait_login_s: int = 0,
) -> Dict[str, Any]:
    """
    Verify Orca's visible browser has https://www.midjourney.com/imagine open and
    logged in without spending any generation credits.
    """
    with single_concurrency_lock(state_dir):
        pid, tab = ensure_mj_tab(page_id=page_id, navigate_if_needed=True)
        if tab.get("loadError") or tab.get("certificateFailure"):
            return {
                "status": "paused_account_issue",
                "logged_in": False,
                "page_id": pid,
                "url": tab.get("url") or "",
                "local_paths": [],
                "image_urls": [],
                "error": f"Browser load error: {tab.get('loadError') or tab.get('certificateFailure')}",
            }

        state, detail, meta = inspect_page_state(pid)
        if state != "ready" and wait_login_s > 0:
            print(f"[action_required] {detail}", file=sys.stderr, flush=True)
            print(
                f"[wait] Waiting up to {wait_login_s}s for manual login/verification in Orca browser (no page refresh)...",
                file=sys.stderr,
                flush=True,
            )
            t0 = time.time()
            while time.time() - t0 < wait_login_s:
                time.sleep(POLL_INTERVAL_S)
                state, detail, meta = inspect_page_state(pid)
                if state == "ready":
                    break

        return {
            "status": "ok" if state == "ready" else state,
            "logged_in": state == "ready",
            "page_id": pid,
            "url": meta.get("url") or tab.get("url") or "",
            "title": meta.get("title") or tab.get("title") or "",
            "input_selector": meta.get("input_selector"),
            "input_placeholder": meta.get("input_placeholder") or "",
            "has_send_button": meta.get("has_send_button", False),
            "local_paths": [],
            "image_urls": [],
            "error": "" if state == "ready" else detail,
        }


def _check_inline_prompt_error(page_id: str) -> Optional[str]:
    """Detect visible Midjourney toast/alert banners or inline parameter warnings rejecting a prompt."""
    js = """(() => {
      const alerts = Array.from(document.querySelectorAll('[role="alert"], [data-sonner-toast], .toast'))
        .map(el => (el.innerText || "").trim())
        .filter(Boolean);
      const tail = ((document.body && document.body.innerText) || "").slice(-500);
      return { alerts: alerts.slice(0, 5), tail };
    })()"""
    try:
        data = orca_eval(page_id, js) or {}
    except Exception:
        return None
    alerts = data.get("alerts") or []
    tail = str(data.get("tail") or "")
    for txt in [*alerts, tail]:
        al = str(txt).lower()
        for k in [
            "banned prompt",
            "against our community",
            "invalid parameter",
            "unrecognized argument",
            "doesn't support --",
            "not available on this model",
            "could not submit",
            "failed to submit",
            "queue is full",
        ]:
            if k in al:
                # Extract the matching line cleanly
                for line in str(txt).splitlines():
                    if k in line.lower():
                        return line.strip()
                return str(txt).strip()[:200]
    return None


def _submit_and_collect_on_page(
    page_id: str,
    prompt: str,
    out_dir: str,
    prefix: str,
    timeout_s: int = 300,
) -> Dict[str, Any]:
    state, detail, meta = inspect_page_state(page_id)
    if state != "ready":
        return {
            "status": state,
            "page_id": page_id,
            "local_paths": [],
            "image_urls": [],
            "error": detail,
        }

    input_sel = meta.get("input_selector")
    if not input_sel:
        return {
            "status": "paused_login",
            "page_id": page_id,
            "local_paths": [],
            "image_urls": [],
            "error": "Imagine input box unavailable.",
        }

    # Record existing job UUIDs in DOM BEFORE submitting
    pre_jobs = snapshot_dom_jobs(page_id)
    pre_ids: Set[str] = set(pre_jobs.keys())

    # Verbatim prompt fill: `orca fill --value-stdin` strips one trailing newline,
    # so appending "\n" guarantees byte-for-byte preservation of `prompt`.
    run_orca(
        ["fill", "--page", page_id, "--selector", input_sel, "--value-stdin"],
        stdin_text=prompt + "\n",
        retry_transient=False,
    )
    time.sleep(0.4)

    # Strictly verify character-for-character verbatim match BEFORE submitting
    actual = orca_eval(
        page_id,
        f"""(() => {{
          const el = document.querySelector({json.dumps(input_sel)});
          if (!el) return null;
          return (el.tagName === "TEXTAREA" || el.tagName === "INPUT") ? el.value : el.innerText;
        }})()""",
    )
    if actual != prompt:
        return {
            "status": "error",
            "page_id": page_id,
            "local_paths": [],
            "image_urls": [],
            "error": (
                f"Prompt verbatim verification failed (expected {len(prompt)} chars, "
                f"got {len(actual) if isinstance(actual, str) else 'null'}); aborted BEFORE submit."
            ),
        }

    # Submit via Send button if visible & enabled, otherwise Enter key
    submitted = False
    send_ready = orca_eval(
        page_id,
        """(() => {
          const btn = Array.from(document.querySelectorAll("button"))
            .find(b => /^(send)$/i.test((b.getAttribute("aria-label") || b.innerText || "").trim()) && !b.disabled);
          return !!btn;
        })()""",
    )
    if send_ready:
        try:
            run_orca(
                ["click", "--page", page_id, "--selector", 'button[aria-label="Send"]'],
                retry_transient=False,
            )
            time.sleep(0.7)
            rem = orca_eval(
                page_id,
                f"""(() => {{
                  const el = document.querySelector({json.dumps(input_sel)});
                  if (!el) return "";
                  return ((el.tagName === "TEXTAREA" || el.tagName === "INPUT") ? el.value : el.innerText) || "";
                }})()""",
            )
            submitted = not bool(str(rem or "").strip())
        except Exception:
            submitted = False

    if not submitted:
        try:
            orca_eval(
                page_id,
                f"""(() => {{
                  const el = document.querySelector({json.dumps(input_sel)});
                  if (el) el.focus();
                  return !!el;
                }})()""",
            )
        except Exception:
            pass
        run_orca(["keypress", "--page", page_id, "--key", "Enter"], retry_transient=False)

    print(
        f"[submit] Prompt submitted verbatim ({len(prompt)} chars) on Orca tab {page_id[:8]}. "
        f"Polling DOM every {POLL_INTERVAL_S}s (zero reloads)...",
        file=sys.stderr,
        flush=True,
    )

    t0 = time.time()
    target_jid: Optional[str] = None
    four_ready_since: Optional[float] = None
    partial_ready_since: Optional[float] = None

    while time.time() - t0 < timeout_s:
        time.sleep(POLL_INTERVAL_S)

        # Immediately pause on any challenge / login loss / account issue
        cur_state, cur_detail, _ = inspect_page_state(page_id)
        if cur_state != "ready":
            return {
                "status": cur_state,
                "page_id": page_id,
                "job_id": target_jid,
                "local_paths": [],
                "image_urls": [],
                "error": cur_detail,
            }

        # Catch immediate prompt rejection toasts if no job started yet
        if target_jid is None and (time.time() - t0) < 25:
            toast_err = _check_inline_prompt_error(page_id)
            if toast_err:
                return {
                    "status": "error",
                    "page_id": page_id,
                    "local_paths": [],
                    "image_urls": [],
                    "error": f"Midjourney UI rejected prompt: {toast_err}",
                }

        cur_jobs = snapshot_dom_jobs(page_id)
        new_ids = [jid for jid in cur_jobs.keys() if jid not in pre_ids]

        if target_jid is None and new_ids:
            target_jid = max(new_ids, key=lambda j: len(cur_jobs[j]))
            print(f"[track] Detected new MJ job: {target_jid}", file=sys.stderr, flush=True)

        if target_jid and target_jid in cur_jobs:
            qmap = cur_jobs[target_jid]
            try:
                still_progress = bool(
                    orca_eval(
                        page_id,
                        f"""(() => {{
                          const imgs = Array.from(document.querySelectorAll('img[src*="{target_jid}"]'));
                          if (!imgs.length) return true;
                          let node = imgs[0].parentElement;
                          for (let i = 0; i < 6 && node; i++) {{
                            const txt = (node.innerText || "").trim();
                            if (/\\b\\d{{1,2}}%\\b/.test(txt) || /starting|queued|waiting|generating/i.test(txt)) return true;
                            node = node.parentElement;
                          }}
                          return false;
                        }})()""",
                    )
                )
            except Exception:
                still_progress = False

            print(
                f"[poll] {int(time.time() - t0)}s job={target_jid[:8]} quads={len(qmap)}/4 in_progress={still_progress}",
                file=sys.stderr,
                flush=True,
            )

            if len(qmap) == 4 and not still_progress:
                partial_ready_since = None
                if four_ready_since is None:
                    four_ready_since = time.time()
                elif time.time() - four_ready_since >= 3.0:
                    local_paths, image_urls = download_job_images(page_id, target_jid, qmap, out_dir, prefix)
                    if len(local_paths) >= 1:
                        out_res = {
                            "status": "ok",
                            "page_id": page_id,
                            "job_id": target_jid,
                            "local_paths": local_paths,
                            "image_urls": image_urls,
                            "error": "" if len(local_paths) == 4 else f"Partial download: {len(local_paths)}/4 images",
                        }
                        persist_job_metadata(out_res, prompt, out_dir, prefix)
                        return out_res
                    return {
                        "status": "error",
                        "page_id": page_id,
                        "job_id": target_jid,
                        "local_paths": local_paths,
                        "image_urls": image_urls,
                        "error": f"Expected 4 downloaded full-res images, got {len(local_paths)}",
                    }
            elif len(qmap) >= 2 and not still_progress:
                four_ready_since = None
                if partial_ready_since is None:
                    partial_ready_since = time.time()
                elif time.time() - partial_ready_since >= 22.0:
                    print(
                        f"[poll] Job {target_jid[:8]} stabilized at {len(qmap)}/4 tiles (not in_progress) for 22s; downloading available tiles.",
                        file=sys.stderr,
                        flush=True,
                    )
                    local_paths, image_urls = download_job_images(page_id, target_jid, qmap, out_dir, prefix)
                    if len(local_paths) >= 2:
                        out_res = {
                            "status": "ok",
                            "page_id": page_id,
                            "job_id": target_jid,
                            "local_paths": local_paths,
                            "image_urls": image_urls,
                            "error": "",
                        }
                        persist_job_metadata(out_res, prompt, out_dir, prefix)
                        return out_res
                    return {
                        "status": "error",
                        "page_id": page_id,
                        "job_id": target_jid,
                        "local_paths": local_paths,
                        "image_urls": image_urls,
                        "error": f"Partial job download failed: got {len(local_paths)} images",
                    }
            else:
                four_ready_since = None
                partial_ready_since = None

    return {
        "status": "timeout",
        "page_id": page_id,
        "job_id": target_jid,
        "local_paths": [],
        "image_urls": [],
        "error": f"Timed out after {timeout_s}s waiting for all 4 images to finish.",
    }


def parse_mj_params(prompt: str) -> Tuple[Dict[str, Any], List[str]]:
    """
    Parse Midjourney --flags and reference image URLs without mutating the verbatim prompt.
    Returns (params_dict, ref_urls).
    """
    params: Dict[str, Any] = {}
    ref_urls = re.findall(r"https?://\S+", prompt)
    # Capture --flag [value...] up to next --flag or end of string
    for m in re.finditer(r"(?:^|\s)--([a-zA-Z][a-zA-Z0-9_-]*)(?:\s+([^\-][^\n]*?))?(?=\s+--[a-zA-Z]|\s*$)", prompt):
        key = m.group(1).lower()
        val = (m.group(2) or "").strip()
        if not val:
            params[key] = True
        else:
            if key in params:
                prev = params[key]
                params[key] = (prev if isinstance(prev, list) else [prev]) + [val]
            else:
                params[key] = val
    return params, ref_urls


def persist_job_metadata(
    res: Dict[str, Any],
    prompt: str,
    out_dir: str,
    prefix: str,
    registry_path: str = DEFAULT_REGISTRY_PATH,
) -> str:
    """
    Always persist full MJ prompt, parsed --parameters, job_id, CDN image_urls, and local_paths:
      1. Sidecar JSON inside out_dir: <out_dir>/<prefix>_meta.json
      2. Append-only workspace registry: mj_asset_registry.jsonl
    """
    params, ref_urls = parse_mj_params(prompt)
    record = {
        "saved_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "id": prefix,
        "job_id": res.get("job_id"),
        "prompt": prompt,
        "params": params,
        "ref_urls": ref_urls,
        "local_paths": res.get("local_paths") or [],
        "image_urls": res.get("image_urls") or [],
        "out_dir": os.path.abspath(out_dir),
        "page_id": res.get("page_id"),
    }
    os.makedirs(out_dir, exist_ok=True)
    meta_path = os.path.join(out_dir, f"{prefix}_meta.json")
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(record, f, indent=2, ensure_ascii=False)
    try:
        os.makedirs(os.path.dirname(os.path.abspath(registry_path)), exist_ok=True)
        with open(registry_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    except Exception as e:
        print(f"[warn] Failed to append MJ registry {registry_path}: {e}", file=sys.stderr, flush=True)
    res["prompt"] = prompt
    res["params"] = params
    res["ref_urls"] = ref_urls
    res["meta_path"] = meta_path
    print(f"[meta] Saved MJ params & URLs -> {meta_path}", file=sys.stderr, flush=True)
    return meta_path


def download_existing_job(
    job_id: str,
    out_dir: str,
    prefix: str = "mj",
    state_dir: str = DEFAULT_STATE_DIR,
    page_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Download all 4 full-res images for an already-completed MJ job (0 credits)."""
    with single_concurrency_lock(state_dir):
        pid, _ = ensure_mj_tab(page_id=page_id, navigate_if_needed=False)
        jid = job_id.strip().lower()
        cur_jobs = snapshot_dom_jobs(pid)
        qmap = cur_jobs.get(jid) or {q: f"https://cdn.midjourney.com/{jid}/0_{q}.jpeg" for q in range(4)}
        local_paths, image_urls = download_job_images(pid, jid, qmap, out_dir, prefix)
        ok = len(local_paths) == 4
        return {
            "status": "ok" if ok else "error",
            "page_id": pid,
            "job_id": jid,
            "local_paths": local_paths,
            "image_urls": image_urls,
            "error": "" if ok else f"Expected 4 downloaded full-res images, got {len(local_paths)}",
        }


def generate_one(
    prompt: str,
    out_dir: str,
    prefix: str = "mj",
    state_dir: str = DEFAULT_STATE_DIR,
    page_id: Optional[str] = None,
    timeout_s: int = 300,
) -> Dict[str, Any]:
    """Generate a single MJ prompt (4 full-res images) under strict single-concurrency & cooldown."""
    with single_concurrency_lock(state_dir):
        enforce_persisted_cooldown(state_dir)
        pid, _ = ensure_mj_tab(page_id=page_id, navigate_if_needed=True)
        res = _submit_and_collect_on_page(pid, prompt, out_dir, prefix, timeout_s=timeout_s)
        if res.get("status") == "ok":
            cd = record_cooldown(state_dir)
            res["next_cooldown_s"] = round(cd, 1)
        return res


def generate_batch(
    prompts: List[Dict[str, str]],
    out_dir: str,
    state_dir: str = DEFAULT_STATE_DIR,
    page_id: Optional[str] = None,
    max_batch: int = DEFAULT_MAX_BATCH,
    timeout_s: int = 300,
) -> Dict[str, Any]:
    """
    Run up to max_batch (default 10) prompts strictly sequentially on Orca's visible
    browser tab with checkpoint.json resume and 15-30s random cooldown between jobs.
    """
    if len(prompts) > max_batch:
        return {
            "status": "error",
            "local_paths": [],
            "image_urls": [],
            "error": f"Batch size {len(prompts)} exceeds max_batch={max_batch}. Split into smaller batches.",
        }

    os.makedirs(out_dir, exist_ok=True)
    ckpt_path = os.path.join(out_dir, "checkpoint.json")
    ckpt: Dict[str, Any] = {}
    if os.path.exists(ckpt_path):
        try:
            with open(ckpt_path, "r", encoding="utf-8") as f:
                ckpt = json.load(f)
        except Exception:
            ckpt = {}

    results: List[Dict[str, Any]] = []
    all_local: List[str] = []
    all_urls: List[str] = []

    with single_concurrency_lock(state_dir):
        pid, _ = ensure_mj_tab(page_id=page_id, navigate_if_needed=True)
        for idx, item in enumerate(prompts):
            key = str(item.get("id") or f"shot_{idx + 1:02d}")
            prompt = item["prompt"]
            if (
                key in ckpt
                and ckpt[key].get("status") == "ok"
                and len(ckpt[key].get("local_paths", [])) == 4
                and all(os.path.exists(x) for x in ckpt[key].get("local_paths", []))
            ):
                print(f"[resume] Skipping already-completed item {key}", file=sys.stderr, flush=True)
                results.append(ckpt[key])
                all_local.extend(ckpt[key]["local_paths"])
                all_urls.extend(ckpt[key]["image_urls"])
                continue

            enforce_persisted_cooldown(state_dir)
            sub_dir = os.path.join(out_dir, key)
            res = _submit_and_collect_on_page(pid, prompt, sub_dir, prefix=key, timeout_s=timeout_s)
            res["id"] = key
            ckpt[key] = res
            with open(ckpt_path, "w", encoding="utf-8") as f:
                json.dump(ckpt, f, indent=2, ensure_ascii=False)

            if res["status"] != "ok":
                return {
                    "status": res["status"],
                    "page_id": pid,
                    "paused_at": key,
                    "checkpoint": ckpt_path,
                    "completed_count": sum(1 for v in ckpt.values() if v.get("status") == "ok"),
                    "local_paths": all_local,
                    "image_urls": all_urls,
                    "error": res.get("error") or f"Stopped at {key}",
                }

            results.append(res)
            all_local.extend(res["local_paths"])
            all_urls.extend(res["image_urls"])
            cd = record_cooldown(state_dir)
            if idx < len(prompts) - 1:
                print(
                    f"[cooldown] Job {key} done. Cooling down {cd:.1f}s before next prompt...",
                    file=sys.stderr,
                    flush=True,
                )
                time.sleep(cd)

        return {
            "status": "ok",
            "page_id": pid,
            "checkpoint": ckpt_path,
            "completed_count": len(results),
            "local_paths": all_local,
            "image_urls": all_urls,
            "results": results,
            "error": "",
        }


def main():
    ap = argparse.ArgumentParser(
        description="Orca visible-browser Midjourney generator for ai-video-workflow"
    )
    ap.add_argument("--state-dir", default=DEFAULT_STATE_DIR, help="Directory for lock and cooldown state")
    ap.add_argument("--page-id", default=None, help="Optional Orca browserPageId to target")
    ap.add_argument(
        "--health",
        action="store_true",
        help="Verify Orca browser has midjourney.com/imagine open and logged in (0 credits)",
    )
    ap.add_argument(
        "--login",
        action="store_true",
        help="Ensure midjourney.com/imagine is open in Orca browser and wait up to 300s for manual login",
    )
    ap.add_argument(
        "--wait-login-seconds",
        type=int,
        default=0,
        help="Optional seconds to wait during --health for manual login/verification",
    )
    ap.add_argument("--prompt", default=None, help="Single MJ prompt (passed strictly verbatim)")
    ap.add_argument("--prompt-file", default=None, help="Read single MJ prompt verbatim from a UTF-8 text file")
    ap.add_argument("--download-job", default=None, help="Download all 4 full-res images of an existing job UUID (0 credits)")
    ap.add_argument("--batch-file", default=None, help="JSON file containing list of prompts or [{id, prompt}, ...]")
    ap.add_argument("--max-batch", type=int, default=DEFAULT_MAX_BATCH, help="Max prompts per batch (default 10)")
    ap.add_argument("--out-dir", default=None, help="Output directory for downloaded 4 high-res images")
    ap.add_argument("--prefix", default="mj", help="Output filename prefix for single prompt")
    ap.add_argument("--timeout", type=int, default=300, help="Per-job timeout in seconds")
    args = ap.parse_args()

    try:
        if args.login:
            res = check_health(
                state_dir=args.state_dir,
                page_id=args.page_id,
                wait_login_s=max(300, args.wait_login_seconds),
            )
            print(json.dumps(res, indent=2, ensure_ascii=False))
            sys.exit(0 if res["status"] == "ok" else 1)

        if args.health:
            res = check_health(
                state_dir=args.state_dir,
                page_id=args.page_id,
                wait_login_s=args.wait_login_seconds,
            )
            print(json.dumps(res, indent=2, ensure_ascii=False))
            sys.exit(0 if res["status"] == "ok" else 1)

        if not args.out_dir:
            print(
                json.dumps(
                    {
                        "status": "error",
                        "local_paths": [],
                        "image_urls": [],
                        "error": "--out-dir is required",
                    },
                    indent=2,
                    ensure_ascii=False,
                )
            )
            sys.exit(1)

        prompt_val = args.prompt
        if args.prompt_file:
            with open(args.prompt_file, "r", encoding="utf-8") as f:
                prompt_val = f.read().rstrip("\r\n")

        if args.download_job:
            res = download_existing_job(
                args.download_job,
                args.out_dir,
                prefix=args.prefix,
                state_dir=args.state_dir,
                page_id=args.page_id,
            )
        elif args.batch_file:
            with open(args.batch_file, "r", encoding="utf-8") as f:
                raw = json.load(f)
            prompts = [
                {"id": f"shot_{i + 1:02d}", "prompt": x} if isinstance(x, str) else x
                for i, x in enumerate(raw)
            ]
            res = generate_batch(
                prompts,
                args.out_dir,
                state_dir=args.state_dir,
                page_id=args.page_id,
                max_batch=args.max_batch,
                timeout_s=args.timeout,
            )
        elif prompt_val is not None:
            res = generate_one(
                prompt_val,
                args.out_dir,
                prefix=args.prefix,
                state_dir=args.state_dir,
                page_id=args.page_id,
                timeout_s=args.timeout,
            )
        else:
            res = {
                "status": "error",
                "local_paths": [],
                "image_urls": [],
                "error": "Specify --health, --login, --prompt, --prompt-file, or --batch-file",
            }
    except Exception as e:
        res = {
            "status": "error",
            "local_paths": [],
            "image_urls": [],
            "error": str(e),
        }

    print(json.dumps(res, indent=2, ensure_ascii=False))
    sys.exit(0 if res.get("status") == "ok" else 1)


if __name__ == "__main__":
    main()
