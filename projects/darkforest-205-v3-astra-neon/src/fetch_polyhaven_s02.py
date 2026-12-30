#!/usr/bin/env python3
"""Fetch real 4K/2K Poly Haven CC0 scanned PBR textures and 3D botanical tree assets for S02 Cinema.

Outputs under:
  s02_cinema/assets/polyhaven/textures/<role>_<asset_id>/
  s02_cinema/assets/polyhaven/models/<model_id>/
  s02_cinema/assets/polyhaven/polyhaven_manifest.json
"""
from __future__ import annotations

import json
import shutil
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "s02_cinema"))
import s02_cinema_contract as contract

OUT_ROOT = contract.CINEMA_DIR / "assets" / "polyhaven"
TEX_DIR = OUT_ROOT / "textures"
MODEL_DIR = OUT_ROOT / "models"
UA = {"User-Agent": "DF205-S02-Cinema-Fetcher/1.0"}

# Local cache directories to reuse if 4K or matching resolution already exists
LOCAL_CACHES = [
    Path("../day4-voight-kampff/assets/polyhaven/textures"),
    Path("../day5-miller-wave/assets/polyhaven/textures"),
    Path("../kimi-contact-light-1969/assets/polyhaven/textures"),
    ROOT / "assets" / "s01",
]

# Required textures from contract + real scanned tree bark for MI_Bark_Tree
EXTRA_TEXTURES = {
    "bark": "bark_brown_02",
}

# Candidate broadleaf CC0 3D trees on Poly Haven (in preference order)
TREE_MODEL_CANDIDATES = [
    "island_tree_01",
    "jacaranda_tree",
    "island_tree_02",
]


def fetch_json(url: str) -> dict:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def download_file(url: str, dst: Path) -> Path:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists() and dst.stat().st_size > 1024:
        return dst
    tmp = dst.with_suffix(dst.suffix + ".part")
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=120) as resp, open(tmp, "wb") as f:
        shutil.copyfileobj(resp, f)
    tmp.replace(dst)
    return dst


def find_local_cached(filename: str) -> Path | None:
    for cache_root in LOCAL_CACHES:
        if not cache_root.exists():
            continue
        for hit in cache_root.rglob(filename):
            if hit.is_file() and hit.stat().st_size > 1024:
                return hit
    return None


def pick_map_url(files_json: dict, map_keys: list[str], preferred_res=("4k", "2k")) -> tuple[str, str, str] | None:
    """Return (map_key, res, url) picking jpg first, then png."""
    for mk in map_keys:
        node = files_json.get(mk)
        if not isinstance(node, dict):
            continue
        for res in preferred_res:
            res_node = node.get(res)
            if not isinstance(res_node, dict):
                continue
            for fmt in ("jpg", "png"):
                fmt_node = res_node.get(fmt)
                if isinstance(fmt_node, dict) and fmt_node.get("url"):
                    return mk, res, fmt_node["url"]
    return None


def fetch_texture_set(role: str, asset_id: str, preferred_res=("4k", "2k")) -> dict:
    files_json = fetch_json(f"https://api.polyhaven.com/files/{asset_id}")
    dest_dir = TEX_DIR / asset_id
    dest_dir.mkdir(parents=True, exist_ok=True)

    map_specs = {
        "diff": ["Diffuse", "diffuse", "albedo", "col"],
        "nor_gl": ["nor_gl", "Normal", "normal"],
        "rough": ["Rough", "roughness", "rough"],
        "disp": ["Displacement", "disp"],
    }

    result = {
        "role": role,
        "asset_id": asset_id,
        "dir": str(dest_dir),
        "maps": {},
    }

    tasks = []
    for canonical, candidates in map_specs.items():
        picked = pick_map_url(files_json, candidates, preferred_res=preferred_res)
        if not picked:
            continue
        mk, res, url = picked
        fname = Path(url.split("?")[0]).name
        dst = dest_dir / fname
        cached = find_local_cached(fname)
        if cached and not dst.exists():
            shutil.copy2(cached, dst)
            result["maps"][canonical] = {
                "path": str(dst),
                "resolution": res,
                "source": f"cached:{cached}",
                "bytes": dst.stat().st_size,
            }
        else:
            tasks.append((canonical, res, url, dst))

    def _dl(item):
        canonical, res, url, dst = item
        download_file(url, dst)
        return canonical, res, url, dst

    with ThreadPoolExecutor(max_workers=4) as ex:
        for fut in as_completed([ex.submit(_dl, t) for t in tasks]):
            canonical, res, url, dst = fut.result()
            result["maps"][canonical] = {
                "path": str(dst),
                "resolution": res,
                "source": url,
                "bytes": dst.stat().st_size,
            }
    return result


def fetch_tree_model(candidates: list[str], preferred_res=("2k", "1k")) -> dict | None:
    for model_id in candidates:
        try:
            files_json = fetch_json(f"https://api.polyhaven.com/files/{model_id}")
        except Exception as exc:
            print(f"[WARN] Failed metadata for model {model_id}: {exc}")
            continue
        gltf_root = files_json.get("gltf")
        if not isinstance(gltf_root, dict):
            continue
        chosen_res = None
        entry = None
        for res in preferred_res:
            if res in gltf_root and isinstance(gltf_root[res], dict) and "gltf" in gltf_root[res]:
                chosen_res = res
                entry = gltf_root[res]["gltf"]
                break
        if not entry:
            continue

        dest_dir = MODEL_DIR / model_id
        dest_dir.mkdir(parents=True, exist_ok=True)
        main_url = entry["url"]
        main_name = Path(main_url.split("?")[0]).name
        main_dst = dest_dir / main_name

        dl_jobs = [(main_url, main_dst)]
        for rel_path, inc_info in (entry.get("include") or {}).items():
            inc_url = inc_info.get("url")
            if inc_url:
                dl_jobs.append((inc_url, dest_dir / rel_path))

        print(f"[MODEL] Downloading Poly Haven CC0 '{model_id}' ({chosen_res}, {len(dl_jobs)} files)...")
        with ThreadPoolExecutor(max_workers=6) as ex:
            futs = [ex.submit(download_file, u, p) for u, p in dl_jobs]
            for fut in as_completed(futs):
                fut.result()

        return {
            "model_id": model_id,
            "resolution": chosen_res,
            "gltf_path": str(main_dst),
            "files": [str(p) for _, p in dl_jobs],
            "total_bytes": sum(p.stat().st_size for _, p in dl_jobs if p.exists()),
        }
    return None


def main() -> None:
    TEX_DIR.mkdir(parents=True, exist_ok=True)
    MODEL_DIR.mkdir(parents=True, exist_ok=True)

    all_textures = dict(contract.POLYHAVEN_TEXTURES)
    all_textures.update(EXTRA_TEXTURES)

    manifest = {"textures": {}, "models": {}}

    for role, asset_id in all_textures.items():
        print(f"[TEX] Fetching {role} -> {asset_id} (prefer 4K)...")
        try:
            info = fetch_texture_set(role, asset_id, preferred_res=("4k", "2k"))
            manifest["textures"][role] = info
            summary = ", ".join(
                f"{k}={v['resolution']}({v['bytes']//1024}KB)"
                for k, v in info["maps"].items()
            )
            print(f"      OK: {summary}")
        except Exception as exc:
            print(f"[ERR] Texture {role} ({asset_id}) failed: {exc}")
            raise

    tree_info = fetch_tree_model(TREE_MODEL_CANDIDATES, preferred_res=("2k", "1k"))
    if tree_info:
        manifest["models"]["foliage_tree"] = tree_info
        print(f"[MODEL] OK: {tree_info['model_id']} -> {tree_info['gltf_path']} ({tree_info['total_bytes']//1024} KB)")
    else:
        print("[WARN] No Poly Haven tree model downloaded; will synthesize high-detail botanical tree in Blender.")

    manifest_path = OUT_ROOT / "polyhaven_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False))
    print(f"[DONE] Saved manifest -> {manifest_path}")


if __name__ == "__main__":
    main()
