# Climax FX integration for Black Meridian V2

Target Blender 4.3.2 Cycles, 1920 × 804, 24 fps, F1–1152 inclusive. Run these builders once on a fresh scene in the order below. The three shot builders return scene-linked Blender collections. The compositor returns the scene's compositor node tree. There are no frame-change handlers, drivers, external Python dependencies or new bakes.

## Wiring

Put `climax_v2_fx.py` on the builder's import path. Construct the original world, Jupiter, camera, dart and wide fleet first. Pack the images before attaching external volume sequences. Supply the fleet library's **unlinked** source collections, keyed by the original class names. One mapping can serve both shots.

```python
import climax_v2_fx as fx

# S, cam, legs and classes are built by the director.
# Use the world-space center of the breached front ranks.
materials = {}  # optional {"steel": graphite, "hot": hot}
S.frame_set(960)
wake = fx.build_softened_plasma_wake(legs, scene=S)
breach = fx.build_act6a_close_detonation(
    S, cam, classes, fx.VDB_PATH, materials)
inferno = fx.build_act6b_wide_inferno(
    S, cam, (-12., 24., 0.), fx.VDB_PATH, classes, materials)
tree = fx.configure_v2_compositor(S)
S.frame_set(96)
# Save with relative_remap=False next to vdb_cache/.
```

The example center is a suggested placement for the old three-deck formation. Adjust it to the new formation. The module never relocates or hides the director's intact fleet. Keep a clear sightline from the wide camera to the blast and remove any intact instances occupying the core. Keep the fleet visible through F1152. The close set is 5 km away from all wide action and has its own dimmed copy of Jupiter.

## Exact call signatures

```python
build_softened_plasma_wake(legs, scene=None, *, seed=5781)
build_act6a_close_detonation(scene, cam, fleet_collections, vdb_path, materials,
                            frame_start=961, frame_end=1032)
build_act6b_wide_inferno(scene, cam, fleet_center, vdb_path, wreck_collections,
                        materials, frame_start=1033, frame_end=1152)
configure_v2_compositor(scene, frame_end=1152)
```

Frame arguments enforce this cut's fixed ranges. A different range raises `ValueError`. Shot visibility uses keyed `hide_render`. A solid viewport may show inactive stages.

| Argument | Required input |
| --- | --- |
| `scene`, `cam` | Blender Scene and unparented perspective camera Object, XYZ Euler rotation, 36 mm sensor, no tracking constraints or DOF focus object. Set a final Act 5 location, rotation and focus key at F960. Use the 45s world's mesh named exactly `Jupiter \| perijove`, original radius 145 m, origin centered, UV-mapped Storm belts material, unparented and visible. |
| `legs` | Increasing integer frame and world position pairs, e.g. `[(769, (-42,0,1)), (786, (38,2,16)), ...]`. Tuples and mathutils vectors work. An endpoint at 1002 is fine. Motion is linear between points. The default scene is `bpy.context.scene`. |
| `fleet_collections` | `CLASS_02_TRUSS_CARRIER`, `CLASS_01_DREADNOUGHT`, `CLASS_04_SPHERE_TANKER` mapped to static Blender Collections with mesh objects centered at the origin, zero instance offsets, +X forward, lengths around 24 m. Private halves preserve material slots and UVs. The bridge hinge is at class X = −6.85 m. |
| `wreck_collections` | `CLASS_WRECK_HALF_A`, `CLASS_WRECK_HALF_B` mapped to the two fleet-library Collections. |
| `fleet_center` | World XYZ triple in meters. +Y points away from camera, +Z up. All wide plume, light, wreck and camera offsets are relative to this point. |
| `vdb_path` | Pass `fx.VDB_PATH`, exactly `//vdb_cache/data/fluid_data_0001.vdb`. The existing 10 m cache needs density, temperature and flame grids. |
| `materials` | Pass a dict. Both keys are optional. `steel` supplies the close-up plate/girder material, `hot` the molten edge and jets. Defaults are heat-blued metal and orange emission. Wide embers use a private cooling material. |

## Edit and ownership

| Frames | Behavior |
| --- | --- |
| F769–960 | 65 three-frame segments with the 45s legs, fluttering strands, 325 cold sparks and 22 turbulent vapor parcels. The bright phase lasts roughly 12 frames, with wisps fading through age 45. No wake survives the cut. Keep dart translation and stepped orientation. Omit the old five-tube tracer loop and all six `Leading shock` cones. End the old dart and its tracking light at the F961 cut. |
| F961–1032 | Stage origin (5000, 0, 0) m, 35 mm push-in from Y −24.8 toward −21.8 m. Carrier tears at F961, bridge at F964 and tanker at F968. Recoil hits F972 and F994. 14 cached plumes, 264 spinning shards, 224 sparks, 108 tear vents. |
| F1033–1152 | 46 mm wide camera pulls back from (9, −191, 18) to (23, −256, 30) relative to the blast. The original Jupiter follows this camera. Four ignition cores, nine amber lobes and five soot clouds share the central blast. Twelve halves shed 336 embers. Four point and two disk lights fade with the fire. Thermal cooling starts F1105 and reaches deep red at F1152. |

Keep the legacy camera, planet, focus and shutter keys through F960. The builders replace subsequent keys on those paths, hold the outgoing pose at F960 and F1032 and duplicate incoming poses at F960.64 and F1032.64. Leave the 0.48-frame shutter centered. Do not rerun the legacy global interpolation loop after these builders. The old `Silence` marker and old secondary blast events beyond F960 are the director's responsibility. End or dim lingering Act 5 fire sources before the wide return.

The compositor replaces the scene node graph and its animation. It preserves the old AgX Punchy look and early glare values, then keys pre-glare exposure, amber-red bloom and horizontal two-streak glare. Keep the 45s worker's post-AgX `develop()` pass for the lens dirt, vignette and film grain. It should run once per newly rendered PNG. Reuse F193–768 verbatim.

## Worker and verification

- Change the worker's default end, range validation, explicit frame list validation and scene assertions to 1152 at 24 fps. Point its fallback file at the saved V2 blend. Keep relative cache remapping and `scene.frame_set(f)` before each still.
- Validate `fluid_data_0001.vdb` through `fluid_data_0040.vdb` with `range(1, 41)`. Audit any retained legacy plumes separately. Their old offset curves can run beyond their last key if the timeline is extended. This module retimes only its own volumes.
- Every V2 volume starts its sequence at scene frame 1 with duration 1152. Linear offset keys implement `file_index = scene_frame + frame_offset` and hold the cache index outside visibility. Pre-aged lobes enter already developed. The authored integer samples use 8–38, leaving headroom inside 1–40.
- Run `python3 -m py_compile climax_v2_fx.py` and `python3 -B climax_v2_fx.py`. The self-test checks timing, shot boundaries, shutter guards, camera motion, wake continuity, thermal ranges and 36,864 cache samples including hidden frames.
- The local checks use Python and mocked Blender objects. They do not validate Blender RNA or pixels. At integration, inspect F960/961 and F1032/1033 for cut smear, F972/994 for recoil and tank readability, F1076 for the fused blast, and F1152 for dark smoke and dying embers.
