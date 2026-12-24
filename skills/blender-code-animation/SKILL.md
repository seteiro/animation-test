---
name: blender-code-animation
description: Multi-agent procedural 3D animated short production pipeline in Blender 4.3+ (Cycles + AgX + pure Python audio & geometry). Use when producing 10-60s code-driven 3D animations with parallel AI workers, zero external 3D/audio assets, automated physical contact auditing, and GPU/Colab rendering.
---

# Multi-Agent Code-Driven Blender 3D Animation Studio

This skill distills the production-tested workflow used to create 30-second Pixar/blind-box-grade animated shorts in Blender 4.3+ using **100% pure Python code** (zero external `.fbx`/`.glb`/`.wav` downloads) orchestrated across parallel AI coding agents.

## Core Architecture (5 Waves, Zero File Conflicts)

```text
Wave 0: Frozen Spec Contract (film_spec.py)
   ├── Exact world coordinates, surface heights (e.g. BENCH_Z), prop sizes, reach envelope math
   ├── Frozen bone list (all XYZ Euler, NO stretchy-inversion traps) + expression attributes
   └── Frame-accurate SHOTS & KEY_BEATS (24 fps)

Wave 1: Parallel Asset Creation (3 orthogonal workers, CPU-only)
   ├── Worker A (Character): mod_<hero>.py  -> rigged 3D hero + packed procedural face/expression atlas + turnaround & 5-expr CPU renders
   ├── Worker B (Stage/Props): mod_props.py -> hero interactive props + packed PIL/vector text textures + 3D titles + multi-panel CPU QA render
   └── Worker C (Audio): make_soundtrack.py -> pure-stdlib 48kHz stereo soundtrack + KEY_BEATS Foley + Goertzel pitch verification

Gate 1: Mandatory Visual Inspection (Read the rendered turnaround, expr sheet & props sheet BEFORE animating!)

Wave 2: Parallel Performance & Direction (3 orthogonal workers, CPU-only)
   ├── Worker D (Act 1): acting_act1.py     -> frames 1..N, strict handoff state at frame N
   ├── Worker E (Act 2): acting_act2.py     -> frames N+1..END, zero-jump handoff from frame N
   └── Worker F (Director): build_film.py + contact_audit.py + render_film.py

Gate 2: Automated Contact & Framing Audit (contact_audit.py -> MUST reach 0 FAIL) + 8-frame CPU storyboard inspection

Wave 3: Production Cycles OptiX Render (Local RTX / Colab GPU)
   └── Atomic per-frame PNG resume -> ffmpeg H.264/AAC mux -> final MP4 visual QA
```

## Proven Engineering Rules (Learned the Hard Way)

1. **Reach Envelope First, Animation Second**:
   - Before writing a single animation line, solve the exact vertical/horizontal reach equation in `film_spec.py` (e.g., `box_stack_top_z + hero_reach_z >= target_star_z`). Never guess prop sizes!
2. **Drive World Translation/Yaw on the Rig Object, Acting on Pose Bones**:
   - Animate world position & facing yaw on `rig.location` and `rig.rotation_euler.z`, and keep pose bones strictly for local acting. This eliminates Act 1 -> Act 2 handoff jumps and gimbal surprises.
   - Avoid `STRETCH_TO` bone constraints on short chibi limbs (they invert violently during squats); use clean hierarchical FK + `inherit_scale='NONE'` for squash & stretch.
3. **Shader Value Nodes Instead of Python Drivers**:
   - Drive facial expressions, blinking, and glow intensity by keyframing shader `Value` nodes directly (zero Python drivers -> never blocked by Blender `--factory-startup` / `autoexec` restrictions across macOS/Windows/Linux).
4. **Pack All Procedural Textures (`bpy.ops.file.pack_all()`)**:
   - Generate crisp typography/faces via `numpy` (`bpy.data.images.new`) or system `PIL` -> load -> `img.pack()` so `.blend` files transfer cleanly to remote Windows/Linux GPU render machines with zero missing pink textures.
5. **50x-66x Assembly Speedup Trick (`build_film.py`)**:
   - Always build hero + interactive props and execute `animate_act1` / `animate_act2` **BEFORE** importing heavy environment collections (e.g. 2,800-object rooms).
   - Temporarily set `SUBSURF.show_viewport = False` while `animate_act1` / `animate_act2` run iterative IK/floor checks, then restore `show_viewport = True` in `finally:`.
6. **AgX Color Discipline**:
   - Under Blender 4.3 `AgX - Medium High Contrast`, emission strengths `> 5` desaturate into pastel/white. Keep stardust/accent emissions around `3.5–4.5` for vivid warm gold, and deepen matte-vinyl subsurface skin colors slightly so they don't wash out.
7. **Automated Contact Audit (`contact_audit.py`)**:
   - Scan **every MESH object** inside the character collection (not hardcoded names!) across sampled frames + all `KEY_BEATS` for floor/table/box penetration, hand-to-target distance, Act1->Act2 handoff delta, camera room-bounds safety, and NDC framing (zero cropped heads/titles).
8. **Bulletproof Remote GPU Rendering**:
   - Always write each frame to `.tmp_frame_XXXX.png` and `os.replace()` atomically to `frame_XXXX.png` with `> 50KB` resume skipping.
   - Enable `use_persistent_data = True`, `OPENIMAGEDENOISE` with `denoising_use_gpu = True` (works reliably on both RTX 50-series Windows and headless Colab GPUs where `libnvoptix` denoiser may be absent), and `flush=True` per-frame ETA logging.
   - Mux with `-c:v libx264 -preset slow -crf 19 -maxrate 16M -bufsize 32M -pix_fmt yuv420p -movflags +faststart -c:a aac -b:a 192k -ar 48000`.

## Drop-In Character Swapping Pattern

To swap a protagonist without rewriting Act 1 or Act 2:
- Keep the exact bone names, bone local axis convention, `REACH_POSE`, `HAT_SLIDE`, and exported helper API in the new `mod_<new_hero>.py`;
- Inject `sys.modules["mod_<old_hero>"] = mod_<new_hero>` in `build_film.py` before importing `acting_act1` / `acting_act2`.
- Re-run `contact_audit.py` to verify `0 FAIL` on the new character geometry!
