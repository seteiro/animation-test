"""Frozen contract for Direction A: S02 Cinema Photorealism Breakthrough (UE 5.8.4 Path Tracer).

Goal: Match the photographic realism, organic Calatrava/Zaha-Hadid architecture, lush terraced greenery,
crisp 1-5m foreground engineering detail, silver-white sunlit aerial perspective, and glass/chrome
reflections of `refs/bible/S02_ref.jpg` with ZERO plastic look and ZERO kitbash-UFO repetition.

Coordinate conventions:
- Blender GLB export: Z-up, meters (1 unit = 1m). UE Interchange imports 1m -> 100cm cleanly.
- All GLBs MUST have clean non-overlapping UV0 (for 4K PBR texture tiling) and named material slots
  matching `MAT_SLOTS` below so UE automatically binds real 4K scanned PBR MaterialInstances!
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CINEMA_DIR = ROOT / "s02_cinema"
REF_IMAGE = ROOT / "refs" / "bible" / "S02_ref.jpg"
RES_X = 1920
RES_Y = 804

# Exact material slot names shared between A1 (Blender GLBs) and A2 (UE 5.8.4 4K PBR MaterialInstances)
MAT_SLOTS = {
    "MI_BrushedTitanium_Light": "Cool bright brushed titanium / architectural aluminum (4K scanned PBR diff/nor/rough)",
    "MI_BrushedTitanium_Dark": "Anodized gunmetal structural frame / parapet trim (4K scanned PBR)",
    "MI_ChromeHandrail": "Polished stainless steel / chrome handrail & glass clamps (low roughness 0.08-0.16 with micro-scratches)",
    "MI_WetDeckPaving": "Architectural grooved metal/stone skyway deck with subtle rainwater sheen & seam normal map",
    "MI_ArchGlass_Clear": "Physical architectural balustrade & dome glass (high IOR 1.52, crisp specular sky reflection, subtle tint)",
    "MI_CurtainWall_Tower": "4K skyscraper curtain-wall glass facade with crisp aluminum mullions + varied lit/unlit office rooms",
    "MI_Concrete_Weathered": "4K Poly Haven scanned architectural concrete with subtle gravity weathering/grime",
    "MI_Transit_Cyan": "Cool position lights and narrow ion exhaust, confined to transit optics",
    "MI_WarmInterior_Emissive": "Warm 3000K-3500K recessed interior ceiling/office glow & walkway linear strip",
    "MI_Signage_Metal": "High-res PIL engraved brushed-metal safety/directional signage (07树 · 14枝 · 观测廊桥)",
    "MI_Bark_Tree": "Real scanned tree bark PBR for cantilevered park & framing foliage",
    "MI_Foliage_Leaf": "Rich dark-green double-sided botanical leaf shader with subsurface scattering",
}

# 12 distinct organic-futurist hero assets (Z-up meters, pivot well-defined)
BASE_SPECS = [
    {
        "name": "hero_skyway_deck_v2.glb",
        "ue_mesh": "SM_HeroSkywayDeckV2",
        "desc": "Ultra-detailed 1-5m foreground cantilevered skyway segment (40m long along +X, 7m wide Y in [-3.5,3.5], deck top Z=0): stepped titanium parapet with beveled expansion seams, twin polished tubular handrails + machined glass clamp brackets every 2m, clear tempered glass balustrade panels, recessed slotted drainage grates, wet-sheen paneled walkway deck, recessed linear floor light strip, under-deck structural ribs, bolted splice plates, and engraved signage plaque.",
        "slots": ["MI_WetDeckPaving", "MI_BrushedTitanium_Light", "MI_BrushedTitanium_Dark", "MI_ChromeHandrail", "MI_ArchGlass_Clear", "MI_WarmInterior_Emissive", "MI_Signage_Metal"],
    },
    {
        "name": "hero_skyway_tip_v2.glb",
        "ue_mesh": "SM_HeroSkywayTipV2",
        "desc": "Tapered aerodynamic cantilevered observation tip (24m long along +X from X=0 to +24, deck Z=0) matching S02_ref far-end skyway termination with curved glass parapet and recessed lighting.",
        "slots": ["MI_WetDeckPaving", "MI_BrushedTitanium_Light", "MI_ChromeHandrail", "MI_ArchGlass_Clear", "MI_WarmInterior_Emissive"],
    },
    {
        "name": "hero_glass_megatower_left.glb",
        "ue_mesh": "SM_HeroGlassMegatowerLeft",
        "desc": "Colossal curved architectural curtain-wall skyscraper wrapping a mega-trunk (radius 24m, height 280m, Z in [-140, 140]): dense physical horizontal floor slabs every 4.5m, vertical aluminum fins/mullions, reflective curtain-wall facade with glowing office grids, recessed maintenance sky-lobbies.",
        "slots": ["MI_CurtainWall_Tower", "MI_BrushedTitanium_Light", "MI_BrushedTitanium_Dark", "MI_WarmInterior_Emissive"],
    },
    {
        "name": "hero_garden_cantilever_left.glb",
        "ue_mesh": "SM_HeroGardenCantileverLeft",
        "desc": "Sweeping tapered organic cantilevered sky-promenade (75m long along +X, width 11m->6m, deck Z=0) with Calatrava-style sculpted curved titanium under-shell tapering back to trunk, stone/metal sidewalk, recessed planter curbs for real trees/shrubs, low bollards, glass railing.",
        "slots": ["MI_BrushedTitanium_Light", "MI_Concrete_Weathered", "MI_WetDeckPaving", "MI_ChromeHandrail", "MI_ArchGlass_Clear", "MI_WarmInterior_Emissive"],
    },
    {
        "name": "hero_fluted_trunk_a.glb",
        "ue_mesh": "SM_HeroFlutedTrunkA",
        "desc": "Colossal architectural metallic mega-trunk type A (radius 10m, height 120m Z in [0,120]): deep vertical chrome/titanium structural flutes, glass vertical elevator shaft ribbons, horizontal inspection rings, recessed panel seams.",
        "slots": ["MI_BrushedTitanium_Light", "MI_BrushedTitanium_Dark", "MI_CurtainWall_Tower", "MI_WarmInterior_Emissive"],
    },
    {
        "name": "hero_fluted_trunk_b.glb",
        "ue_mesh": "SM_HeroFlutedTrunkB",
        "desc": "Slender ribbed mega-trunk type B (radius 6.5m, height 120m Z in [0,120]): clustered steel vertical columns with diagonal cross-bracing and recessed warm service slits for background variety.",
        "slots": ["MI_BrushedTitanium_Light", "MI_BrushedTitanium_Dark", "MI_WarmInterior_Emissive"],
    },
    {
        "name": "hero_flared_branch_junction.glb",
        "ue_mesh": "SM_HeroFlaredBranchJunction",
        "desc": "Organic Calatrava/Zaha-Hadid sweeping flared branch collar (origin at trunk center Z=0, extends 32m vertically and flares organically into 2-3 tapered curved horizontal blade arms up to 48m long) — eliminates rigid 90-degree cylinder-box joints!",
        "slots": ["MI_BrushedTitanium_Light", "MI_BrushedTitanium_Dark", "MI_ChromeHandrail", "MI_WarmInterior_Emissive"],
    },
    {
        "name": "hero_biodome_calyx_a.glb",
        "ue_mesh": "SM_HeroBiodomeCalyxA",
        "desc": "Sculpted organic glass-ribbed botanical calyx bio-dome (width 34m, height 28m, origin at top structural neck Z=0): sweeping curved geodesic titanium ribs cradling faceted transparent dome glass, 5 curved internal terraced floor plates, warm interior atrium glow — matches S02_ref midground hero glass pod!",
        "slots": ["MI_BrushedTitanium_Light", "MI_ArchGlass_Clear", "MI_CurtainWall_Tower", "MI_WarmInterior_Emissive", "MI_Foliage_Leaf"],
    },
    {
        "name": "hero_biodome_teardrop_b.glb",
        "ue_mesh": "SM_HeroBiodomeTeardropB",
        "desc": "Elongated suspended crystal-ribbed teardrop spire pod (width 22m, height 38m, origin Z=0): sleek vertical aerodynamic glass shell with curved exterior ribs and tapered lower spire, distinct silhouette from Calyx A.",
        "slots": ["MI_BrushedTitanium_Light", "MI_BrushedTitanium_Dark", "MI_ArchGlass_Clear", "MI_WarmInterior_Emissive", "MI_Foliage_Leaf"],
    },
    {
        "name": "hero_biodome_terrace_c.glb",
        "ue_mesh": "SM_HeroBiodomeTerraceC",
        "desc": "Asymmetric cantilevered residential terrace cluster (width 38m, depth 20m, height 18m): stepped glass pavilions with open garden decks and deep curved structural keel.",
        "slots": ["MI_BrushedTitanium_Light", "MI_Concrete_Weathered", "MI_CurtainWall_Tower", "MI_WarmInterior_Emissive", "MI_Foliage_Leaf"],
    },
    {
        "name": "hero_foliage_tree.glb",
        "ue_mesh": "SM_HeroFoliageTree",
        "desc": "High-detail realistic botanical tree/canopy (imported from Poly Haven CC0 3D asset or dense branching trunk + multi-thousand individual angled leaf cards, height ~8m, base Z=0) for left sky-promenade park & top-right foreground framing canopy.",
        "slots": ["MI_Bark_Tree", "MI_Foliage_Leaf"],
    },
    {
        "name": "hero_canyon_flyer.glb",
        "legacy": True,
        "ue_mesh": "SM_HeroCanyonFlyer",
        "desc": "Sleek white-silver aerodynamic teardrop aero-craft (length 6.5m) with tinted glass canopy and crisp cyan-white tail light, for small-scale aerial traffic deep in the sunlit canyon.",
        "slots": ["MI_BrushedTitanium_Light", "MI_ArchGlass_Clear", "MI_WarmInterior_Emissive"],
    },
]

# V3 vehicles face +X, centred on the chassis. The hub origin is its foot.
# The bridge starts at the deck centre and ends along +X at an equal elevation.
_VEHICLE = ["MI_BrushedTitanium_Dark", "MI_BrushedTitanium_Light", "MI_ChromeHandrail",
            "MI_ArchGlass_Clear", "MI_WarmInterior_Emissive", "MI_Transit_Cyan"]
_STRUCTURE = _VEHICLE[:-1] + ["MI_WetDeckPaving"]
V3_SPECS = [
    dict(name="hero_vtol_spinner.glb", ue_mesh="SM_HeroVtolSpinner", nanite=True,
         desc="5.8 m low-slung twin-duct urban spinner", slots=list(_VEHICLE)),
    dict(name="hero_sky_shuttle.glb", ue_mesh="SM_HeroSkyShuttle", nanite=True,
         desc="22 m articulated window-band transit car", slots=list(_VEHICLE)),
    dict(name="hero_megatrunk_hub_overlook.glb", ue_mesh="SM_HeroMegatrunkHubOverlook", nanite=True,
         desc="110 m cathedral hub with six ribbed galleries", slots=_STRUCTURE+["MI_Foliage_Leaf"]),
    dict(name="hero_skybridge_curved_overlook.glb", ue_mesh="SM_HeroSkybridgeCurvedOverlook", nanite=True,
         desc="120 m curved spine with suspended deck and glazed rails", slots=list(_STRUCTURE)),
]
ASSET_SPECS = BASE_SPECS + V3_SPECS

# Required 4K (or 2K fallback) scanned PBR texture sets to fetch from Poly Haven CC0 API
POLYHAVEN_TEXTURES = {
    "titanium": "metal_plate_02",        # diff, nor_gl, rough
    "concrete": "concrete_layers_02",    # diff, nor_gl, rough
    "paving": "concrete_floor_painted",  # diff, nor_gl, rough (for architectural deck micro-detail)
    "metal_dark": "rusty_metal_02",      # subtle weathered variation
}
