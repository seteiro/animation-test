#!/usr/bin/env python3
"""
Unified AI Video Generation CLI for ai-video-workflow.
Reads credentials at runtime from local config files (never hardcodes secrets):
  - provider=aistudio   : ~/.config/aistudio_api_key (Google AI Studio Interactions API)
                          Models: gemini-omni-1.2-flash (default), gemini-omni-1.1-flash
                          Supports multi-reference images, previous_interaction_id (multi-turn edit/extend), native 48kHz audio
  - provider=minimax    : ~/.config/magpie/providers.json ("minimax") -> https://api.minimax.io/v2/video_generation
                          Models: MiniMax-H3 (default, native 2K/768P + stereo audio, first_frame/last_frame/reference_image)
  - provider=kodo       : ~/.config/magpie/providers.json ("kodo")
                          Models: MiniMax-H3, MiniMax-H3-Max, MiniMax-H3-Highspeed, kling-3.0-omni, kling-3.0, wan3.0-video-prime, viduq3-pro
  - provider=openrouter : ~/.config/magpie/providers.json ("OpenRouter")
                          Models: minimax/hailuo-3, minimax/hailuo-3-max, bytedance/seedance-2.6, bytedance/seedance-2.0
"""
from __future__ import annotations

import argparse
import base64
import json
import mimetypes
import os
import struct
import sys
import time
import urllib.error
import urllib.request


def load_magpie_key(provider_name: str) -> str:
    env_map = {
        "minimax": ["MINIMAX_API_KEY"],
        "kodo": ["KODO_API_KEY", "OPENKODO_API_KEY"],
        "openrouter": ["OPENROUTER_API_KEY"],
    }
    for env_name in env_map.get(provider_name.lower(), []):
        val = os.environ.get(env_name)
        if val and val.strip():
            return val.strip()
    cfg_path = os.path.expanduser("~/.config/magpie/providers.json")
    if not os.path.exists(cfg_path):
        raise RuntimeError(f"Magpie config not found: {cfg_path}")
    data = json.load(open(cfg_path, "r", encoding="utf-8"))
    target = provider_name.lower()
    for p in data.get("providers", []):
        names = [str(p.get("name") or "").lower(), str(p.get("id") or "").lower()]
        if target in names:
            k = p.get("key") or p.get("apiKey") or p.get("api_key")
            if k:
                return k
    raise RuntimeError(f"API key not found in Magpie for provider={provider_name}")


def load_aistudio_key() -> str:
    env_k = os.environ.get("AISTUDIO_API_KEY") or os.environ.get("GEMINI_API_KEY")
    if env_k and env_k.strip():
        return env_k.strip()
    fp = os.path.expanduser("~/.config/aistudio_api_key")
    if os.path.exists(fp):
        return open(fp, "r", encoding="utf-8").read().strip()
    raise RuntimeError("AI Studio API key not found at ~/.config/aistudio_api_key or AISTUDIO_API_KEY")


def to_image_url(path_or_url: str) -> str:
    if path_or_url.startswith(("http://", "https://", "data:")):
        return path_or_url
    mime, _ = mimetypes.guess_type(path_or_url)
    mime = mime or "image/png"
    with open(path_or_url, "rb") as f:
        b64 = base64.b64encode(f.read()).decode("ascii")
    return f"data:{mime};base64,{b64}"


def to_aistudio_image_part(path_or_url: str) -> dict:
    if path_or_url.startswith(("http://", "https://")):
        return {"type": "image", "uri": path_or_url}
    mime, _ = mimetypes.guess_type(path_or_url)
    mime = mime or "image/png"
    with open(path_or_url, "rb") as f:
        b64 = base64.b64encode(f.read()).decode("ascii")
    return {"type": "image", "data": b64, "mime_type": mime}


def req_json(url: str, hdrs: dict, method: str = "GET", body=None):
    h = dict(hdrs)
    raw = None
    if body is not None:
        h["Content-Type"] = "application/json"
        raw = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=raw, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        txt = e.read().decode("utf-8", errors="ignore")
        try:
            return e.code, json.loads(txt)
        except Exception:
            return e.code, {"raw": txt[:800]}


def download_file(url: str, hdrs: dict, out_path: str) -> int:
    req = urllib.request.Request(url, headers=hdrs)
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with urllib.request.urlopen(req, timeout=120) as r:
        content = r.read()
    with open(out_path, "wb") as f:
        f.write(content)
    return len(content)


def inspect_mp4(path: str) -> dict:
    data = open(path, "rb").read()
    tracks = []

    def walk(buf, s, e, cur):
        pos = s
        while pos + 8 <= e:
            sz, typ = struct.unpack(">I4s", buf[pos : pos + 8])
            if sz == 0:
                sz = e - pos
            elif sz == 1:
                sz = struct.unpack(">Q", buf[pos + 8 : pos + 16])[0]
            if sz < 8 or pos + sz > e:
                break
            t = typ.decode("latin1")
            if t == "trak":
                tr = {}
                walk(buf, pos + 8, pos + sz, tr)
                tracks.append(tr)
            elif t in ("moov", "mdia", "minf", "stbl"):
                walk(buf, pos + 8, pos + sz, cur)
            elif t == "mdhd":
                ver = buf[pos + 8]
                if ver == 0:
                    ts, dur = struct.unpack(">II", buf[pos + 20 : pos + 28])
                else:
                    ts, dur = struct.unpack(">IQ", buf[pos + 28 : pos + 40])
                cur["timescale"] = ts
                cur["duration_s"] = round(dur / ts, 3) if ts else 0
            elif t == "tkhd":
                ver = buf[pos + 8]
                off = pos + (84 if ver == 0 else 96)
                w, h = struct.unpack(">II", buf[off : off + 8])
                cur["width"], cur["height"] = int(w / 65536), int(h / 65536)
            elif t == "stsz":
                _, cnt = struct.unpack(">II", buf[pos + 12 : pos + 20])
                cur["samples"] = cnt
            pos += sz

    walk(data, 0, len(data), {})
    return {"bytes": len(data), "tracks": tracks}


def run_aistudio(args):
    key = load_aistudio_key()
    base = "https://generativelanguage.googleapis.com/v1beta/interactions"
    hdrs = {"x-goog-api-key": key, "User-Agent": "curl/8.0"}
    model = args.model or "gemini-omni-1.2-flash"

    prompt_text = args.prompt
    if args.seconds or args.resolution or args.aspect_ratio:
        hints = []
        if args.seconds:
            hints.append(f"Duration: {args.seconds} seconds")
        if args.resolution:
            hints.append(f"Resolution: {args.resolution}")
        if args.aspect_ratio:
            hints.append(f"Aspect ratio: {args.aspect_ratio}")
        prompt_text = f"{prompt_text} ({', '.join(hints)})."

    if args.ref_image or args.first_frame or args.last_frame:
        parts = []
        for img in args.ref_image:
            parts.append(to_aistudio_image_part(img))
        if args.first_frame:
            parts.append(to_aistudio_image_part(args.first_frame))
        if args.last_frame:
            parts.append(to_aistudio_image_part(args.last_frame))
        parts.append({"type": "text", "text": prompt_text})
        inp = parts
    else:
        inp = prompt_text

    payload = {
        "model": model,
        "input": inp,
        "background": True,
        "response_modalities": ["video"],
    }
    if args.previous_id:
        payload["previous_interaction_id"] = args.previous_id

    t0 = time.time()
    code, resp = req_json(base, hdrs, "POST", payload)
    print(f"[submit] provider=aistudio model={model} HTTP {code}: id={resp.get('id')} status={resp.get('status')}", flush=True)
    if code not in (200, 201, 202) or not resp.get("id"):
        print(json.dumps(resp, ensure_ascii=False)[:800], file=sys.stderr)
        sys.exit(1)

    iid = resp["id"]
    poll_url = f"{base}/{iid}"
    while time.time() - t0 < args.timeout:
        st = resp.get("status")
        print(f"[poll] {int(time.time()-t0)}s status={st}", flush=True)
        if st in ("completed", "succeeded", "COMPLETE"):
            raw = None
            uri = None
            for step in resp.get("steps", []):
                if step.get("type") == "model_output":
                    for c in step.get("content", []):
                        if c.get("type") == "video":
                            if c.get("data"):
                                raw = base64.b64decode(c["data"])
                            elif c.get("uri"):
                                uri = c["uri"]
            if raw is None and uri is None:
                for c in resp.get("outputs", []):
                    if isinstance(c, dict) and c.get("type") == "video":
                        if c.get("data"):
                            raw = base64.b64decode(c["data"])
                        elif c.get("uri"):
                            uri = c["uri"]
            os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
            if raw is not None:
                with open(args.out, "wb") as f:
                    f.write(raw)
                nbytes = len(raw)
            elif uri is not None:
                nbytes = download_file(uri, hdrs, args.out)
            else:
                print("[error] Completed interaction contained no video payload", file=sys.stderr)
                sys.exit(2)
            meta = inspect_mp4(args.out)
            print(json.dumps({
                "ok": True,
                "provider": "aistudio",
                "model": model,
                "id": iid,
                "elapsed_s": round(time.time() - t0, 1),
                "usage": resp.get("usage"),
                "out": args.out,
                "bytes": nbytes,
                "meta": meta,
            }, indent=2, ensure_ascii=False))
            return
        if st in ("failed", "cancelled", "FAILED"):
            print(f"[failed] {json.dumps(resp, ensure_ascii=False)[:800]}", file=sys.stderr)
            sys.exit(2)
        time.sleep(args.poll_interval)
        pc, resp = req_json(poll_url, hdrs, "GET")
        if pc != 200:
            print(f"[poll_err] HTTP {pc}: {json.dumps(resp, ensure_ascii=False)[:400]}", file=sys.stderr)
            sys.exit(2)

    print(f"[timeout] interaction {iid} still not done after {args.timeout}s", file=sys.stderr)
    sys.exit(3)


def run_minimax_v2(args):
    key = load_magpie_key("minimax")
    base = "https://api.minimax.io/v2/video_generation"
    hdrs = {"Authorization": f"Bearer {key}", "User-Agent": "curl/8.0"}
    model = args.model or "MiniMax-H3"

    content = [{"type": "text", "text": args.prompt}]
    has_frame = bool(args.first_frame or args.last_frame)
    if args.first_frame:
        content.append({
            "type": "image_url",
            "image_url": {"url": to_image_url(args.first_frame)},
            "role": "first_frame",
        })
    if args.last_frame:
        content.append({
            "type": "image_url",
            "image_url": {"url": to_image_url(args.last_frame)},
            "role": "last_frame",
        })
    if args.ref_image and not has_frame:
        for img in args.ref_image:
            content.append({
                "type": "image_url",
                "image_url": {"url": to_image_url(img)},
                "role": "reference_image",
            })

    res = str(args.resolution or "768P").upper()
    if res not in ("768P", "1080P", "2K"):
        res = "768P"

    payload = {
        "model": model,
        "content": content,
        "duration": args.seconds,
        "resolution": res,
    }
    if not has_frame and args.aspect_ratio:
        payload["ratio"] = args.aspect_ratio

    t0 = time.time()
    code, resp = req_json(base, hdrs, "POST", payload)
    print(f"[submit] provider=minimax model={model} HTTP {code}: {json.dumps(resp, ensure_ascii=False)[:500]}", flush=True)
    tid = resp.get("task_id") or (resp.get("task") or {}).get("id") or resp.get("id")
    if code not in (200, 201, 202) or not tid:
        sys.exit(1)

    poll_url = f"https://api.minimax.io/v2/query/video_generation/{tid}"
    while time.time() - t0 < args.timeout:
        time.sleep(args.poll_interval)
        try:
            pc, pr = req_json(poll_url, hdrs, "GET")
        except Exception as e:
            print(f"[poll] {int(time.time()-t0)}s transient network error ({e}); retrying...", flush=True)
            continue
        task = pr.get("task") if isinstance(pr.get("task"), dict) else pr
        st = str(task.get("status") or "").lower()
        print(f"[poll] {int(time.time()-t0)}s HTTP {pc} status={st}", flush=True)
        if st in ("succeeded", "success", "completed"):
            dl_url = None
            tc = task.get("content")
            if isinstance(tc, dict):
                dl_url = tc.get("url") or tc.get("video_url")
            elif isinstance(tc, list):
                for item in tc:
                    if isinstance(item, dict) and (item.get("url") or item.get("video_url")):
                        dl_url = item.get("url") or item.get("video_url")
                        break
            dl_url = dl_url or task.get("url") or pr.get("url")
            if not dl_url and task.get("file_id"):
                _, fr = req_json(f"https://api.minimax.io/v1/files/retrieve?file_id={task['file_id']}", hdrs, "GET")
                dl_url = (fr.get("file") or {}).get("download_url")
            if not dl_url:
                print(f"[error] Succeeded but no download url: {json.dumps(pr, ensure_ascii=False)[:600]}", file=sys.stderr)
                sys.exit(2)
            nbytes = download_file(dl_url, {"User-Agent": hdrs["User-Agent"]}, args.out)
            meta = inspect_mp4(args.out)
            print(json.dumps({
                "ok": True,
                "provider": "minimax",
                "model": model,
                "id": tid,
                "resolution": res,
                "elapsed_s": round(time.time() - t0, 1),
                "out": args.out,
                "bytes": nbytes,
                "meta": meta,
            }, indent=2, ensure_ascii=False))
            return
        if st in ("failed", "fail", "cancelled", "error"):
            print(f"[failed] {json.dumps(pr, ensure_ascii=False)[:800]}", file=sys.stderr)
            sys.exit(2)

    print(f"[timeout] job {tid} still not done after {args.timeout}s", file=sys.stderr)
    sys.exit(3)


def main():
    ap = argparse.ArgumentParser(description="Generate video via Official MiniMax V2 (MiniMax-H3), Google AI Studio (Gemini Omni), OpenKodo, or OpenRouter")
    ap.add_argument("--provider", choices=["minimax", "kodo", "aistudio", "openrouter"], default="minimax")
    ap.add_argument("--model", default=None, help="Defaults: minimax=MiniMax-H3, kodo=MiniMax-H3, aistudio=gemini-omni-1.2-flash, openrouter=minimax/hailuo-3")
    ap.add_argument("--prompt", required=True)
    ap.add_argument("--seconds", type=int, default=5)
    ap.add_argument("--resolution", default="768p")
    ap.add_argument("--aspect-ratio", default="16:9")
    ap.add_argument("--audio", action="store_true", help="Explicitly request native audio")
    ap.add_argument("--ref-image", action="append", default=[], help="Reference image path or URL (repeatable)")
    ap.add_argument("--first-frame", default=None, help="First frame image path or URL")
    ap.add_argument("--last-frame", default=None, help="Last frame image path or URL")
    ap.add_argument("--previous-id", default=None, help="Previous interaction ID for multi-turn video edit/extend (aistudio)")
    ap.add_argument("--out", required=True, help="Output .mp4 path")
    ap.add_argument("--timeout", type=int, default=420)
    ap.add_argument("--poll-interval", type=int, default=5)
    args = ap.parse_args()

    if args.provider == "aistudio":
        return run_aistudio(args)
    if args.provider == "minimax":
        return run_minimax_v2(args)

    if args.provider == "kodo":
        model = args.model or "MiniMax-H3"
        key = load_magpie_key("kodo")
        base = "https://api.openkodo.dev/v1/videos"
        hdrs = {"Authorization": f"Bearer {key}", "User-Agent": "magpie"}
        payload = {
            "model": model,
            "prompt": args.prompt,
            "seconds": args.seconds,
            "resolution": args.resolution,
            "aspect_ratio": args.aspect_ratio,
        }
        if args.audio:
            payload["generate_audio"] = True
        if args.ref_image:
            payload["reference_images"] = [{"url": to_image_url(x)} for x in args.ref_image]
        if args.first_frame:
            payload["first_frame_image"] = to_image_url(args.first_frame)
        if args.last_frame:
            payload["last_frame_image"] = to_image_url(args.last_frame)
    else:
        model = args.model or "minimax/hailuo-3"
        key = load_magpie_key("OpenRouter")
        base = "https://openrouter.ai/api/v1/videos"
        hdrs = {"Authorization": f"Bearer {key}", "User-Agent": "curl/8.0"}
        payload = {
            "model": model,
            "prompt": args.prompt,
            "duration": args.seconds,
            "resolution": args.resolution,
            "aspect_ratio": args.aspect_ratio,
        }
        if args.audio:
            payload["generate_audio"] = True
        if args.ref_image:
            payload["reference_images"] = [{"url": to_image_url(x)} for x in args.ref_image]
        frame_images = []
        if args.first_frame:
            frame_images.append({"frame_type": "first_frame", "url": to_image_url(args.first_frame)})
        if args.last_frame:
            frame_images.append({"frame_type": "last_frame", "url": to_image_url(args.last_frame)})
        if frame_images:
            payload["frame_images"] = frame_images

    t0 = time.time()
    code, resp = req_json(base, hdrs, "POST", payload)
    print(f"[submit] provider={args.provider} model={model} HTTP {code}: {json.dumps(resp, ensure_ascii=False)[:400]}", flush=True)
    if code not in (200, 201, 202) or not resp.get("id"):
        sys.exit(1)

    vid = resp["id"]
    poll_url = resp.get("polling_url") or f"{base}/{vid}"
    while time.time() - t0 < args.timeout:
        time.sleep(args.poll_interval)
        try:
            pc, pr = req_json(poll_url, hdrs, "GET")
        except Exception as e:
            print(f"[poll] {int(time.time()-t0)}s transient network error ({e}); retrying...", flush=True)
            continue
        st = pr.get("status")
        print(f"[poll] {int(time.time()-t0)}s status={st} progress={pr.get('progress')}", flush=True)
        if st in ("completed", "succeeded"):
            unsigned = pr.get("unsigned_urls") or []
            if unsigned:
                nbytes = download_file(unsigned[0], {"User-Agent": hdrs["User-Agent"]}, args.out)
            else:
                dl_url = pr.get("url") or (pr.get("urls") or [None])[0] or f"{base}/{vid}/content"
                nbytes = download_file(dl_url, hdrs, args.out)
            meta = inspect_mp4(args.out)
            print(json.dumps({
                "ok": True,
                "provider": args.provider,
                "model": model,
                "id": vid,
                "elapsed_s": round(time.time() - t0, 1),
                "out": args.out,
                "bytes": nbytes,
                "meta": meta,
            }, indent=2, ensure_ascii=False))
            return
        if st in ("failed", "cancelled", "error"):
            print(f"[failed] {json.dumps(pr, ensure_ascii=False)}", file=sys.stderr)
            sys.exit(2)

    print(f"[timeout] job {vid} still not done after {args.timeout}s", file=sys.stderr)
    sys.exit(3)


if __name__ == "__main__":
    main()
