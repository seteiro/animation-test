# Hardware PCB Assets (Companion Repository)

The real 3D PCB hardware files (`xmas_pelican.glb` and `components_manifest.json`) are maintained in the dedicated hardware repository so hardware CAD/fabrication files and video animation workflows stay cleanly separated:

- **Hardware Repo**: https://github.com/seteiro/hardware-test/tree/main/pcb/02-xmas-pelican-bike-light/build

To reproduce the Blender build locally, either:

```bash
# Option A: point XMAS_PELICAN_HARDWARE_DIR to a clone of seteiro/hardware-test
export XMAS_PELICAN_HARDWARE_DIR="/path/to/hardware-test/pcb/02-xmas-pelican-bike-light/build"

# Option B: download the two files into this assets/ directory
curl -L -o xmas_pelican.glb \
  https://raw.githubusercontent.com/seteiro/hardware-test/main/pcb/02-xmas-pelican-bike-light/build/xmas_pelican.glb
curl -L -o components_manifest.json \
  https://raw.githubusercontent.com/seteiro/hardware-test/main/pcb/02-xmas-pelican-bike-light/build/components_manifest.json
```
