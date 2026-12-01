# RiverRise 3D: Universal (+1m) Flood Explorer

![QGIS](https://img.shields.io/badge/QGIS-3.16%2B-green.svg)
![License](https://img.shields.io/badge/License-GPLv3-blue.svg)
![Python](https://img.shields.io/badge/Python-3.x-yellow.svg)

A universal **QGIS 3** plugin for `+1m` incremental river-level flood simulation on **any Digital Elevation Model (DEM)** (`.tif`, `.tiff`, `.img`, `.vrt`, `.asc`, or any local raster layer already loaded in QGIS).

---

## Features

- **Universal DEM & CRS Support**: Works with any geographic (`EPSG:4326`) or projected/UTM DEM, preserving native CRS for all outputs and computing accurate area in hectares (`ha`) and `km²`.
- **Priority-Flood D8 Drainage & HAND**:
  - Automatically fills depressions using Priority-Flood (`eps = 1e-4` flat gradient) so every pixel drains continuously.
  - Extracts multi-tier drainage channels (**Tributaries**, **Streams**, **Main River**) with selectable **Channel Density** (`High`, `Medium`, `Main Rivers Only`).
  - Computes **Height Above Nearest Drainage (HAND)** for physically grounded flood depth mapping.
- **Watershed & Micro-Watershed Delineation**:
  - One-click delineation of **Macro Watersheds** and junction-based **Micro-Watersheds** with `ws_id`, `mws_id`, and `area_ha` attributes.
  - Export both layers directly as GeoPackage (`.gpkg`).
- **High-Resolution Satellite Background**:
  - Adds **Esri World Imagery** XYZ basemap (`zmax=19`) with smooth bilinear resampling (`QgsBilinearRasterResampler`).
- **+1m Incremental Flood Simulation**:
  - Interactive slider (`+0 m` to `+15 m`), `-1 m` / `+1 m River Rise` buttons, and **Auto-Rise** timer (`0.5s`, `1s`, `2s`, `3s`, `5s` per `1m`).
  - Live severity badges (`NORMAL`, `LOW FLOOD (LFL)`, `DANGER LEVEL`, `HFL EXCEEDED`) and newly vs. previously submerged area stats.
- **Smooth Raster & Polygon Vector Exports**:
  - Export smoothed flood zones as **GeoTIFF** (`.tif`) or polygonized **Vector Files** (`.geojson`, `.shp`, `.gpkg`) with `zone_val`, `level_m`, and `zone_type` attributes.
- **Interactive 3D Flood Visualization**:
  - Built-in **Three.js WebGL 3D viewer** with high-resolution draped satellite texture, `OrbitControls`, vertical exaggeration (`1x`–`5x`), and live `+1m` Auto-Rise.

---

## Installation

### Requirements
- **QGIS 3.16 or newer** (uses QGIS built-in `numpy`, `scipy`, `osgeo.gdal`, `PIL`).

### Method 1: Install from ZIP (Recommended)
1. Download `river_rise_flood_explorer.zip` from the repository Releases (or compress the `river_rise_flood_explorer/` folder into a `.zip` file).
2. Open **QGIS**.
3. Go to **Plugins → Manage and Install Plugins...**
4. Select the **Install from ZIP** tab on the left.
5. Browse to `river_rise_flood_explorer.zip` and click **Install Plugin**.
6. Go to the **Installed** tab and ensure **RiverRise 3D: Universal (+1m) Flood Explorer** is checked.

### Method 2: Manual Installation
1. Clone or download this repository.
2. Copy the `river_rise_flood_explorer/` folder into your QGIS plugins directory:
   - **Windows**: `%APPDATA%\QGIS\QGIS3\profiles\default\python\plugins\`
   - **Linux**: `~/.local/share/QGIS/QGIS3/profiles\default/python/plugins/`
   - **macOS**: `~/Library/Application Support/QGIS/QGIS3/profiles/default/python/plugins/`
3. Restart QGIS, then open **Plugins → Manage and Install Plugins... → Installed** and enable **RiverRise 3D: Universal (+1m) Flood Explorer**.

---

## How to Use

### Step 1: Open the Plugin Panel
- Click the **RiverRise 3D: Universal (+1m) Flood Explorer** icon on the QGIS toolbar, or open **Plugins → RiverRise 3D**.
- A dockable panel opens on the right side of QGIS.

### Step 2: Load Satellite Background & Any DEM
1. *(Optional)* Click **Add Esri Satellite Background** to load high-resolution Esri World Imagery behind your layers.
2. Load your DEM using either option:
   - **From QGIS**: Select a DEM raster layer from **Select Loaded DEM Layer in QGIS** and click **Analyze**.
   - **From Disk**: Click **Or Browse Any DEM File (.tif)...** and pick any `.tif`, `.tiff`, `.img`, `.vrt`, or `.asc` file.
3. The plugin automatically computes Priority-Flood D8 drainage lines (`Drainage Lines` layer) and Height Above Nearest Drainage (HAND), and zooms to the DEM extent.
4. Use **Channel Density** (`High (Fine Tributaries)`, `Medium (Standard)`, `Main Rivers Only`) to adjust tributary density.

### Step 3: Run +1m River Level Flood Simulation
- Drag the **River Water Level Increase (+1m)** slider from `+0 m` to `+15 m`, or click **+ 1 m River Rise** / **- 1 m**.
- Click **▶ Auto-Rise** to animate water rising step-by-step, and choose the interval (`0.5s / 1m` to `5s / 1m`) from the dropdown.
- Watch the QGIS canvas update with:
  - **Cyan-Blue (`#38bdf8`)**: Newly submerged area from the latest `+1m` rise.
  - **Deep Flood Blue (`#1d4ed8`)**: Previously submerged area.
- Check the **Flooded Area & +1m Growth** box for live total/incremental area (`ha` and `km²`) and status (`NORMAL`, `LOW FLOOD (LFL)`, `DANGER LEVEL`, `HFL EXCEEDED`).

### Step 4: Generate Watersheds & Micro-Watersheds
- Click **Generate Watersheds & Micro-Watersheds** to delineate:
  - **Watersheds** (amber outlines, `ws_id`, `area_ha`)
  - **Micro-Watersheds** (emerald outlines, `mws_id`, `area_ha`)
- Click **Export...** next to it to save `watersheds.gpkg` and `micro_watersheds.gpkg` to a folder.

### Step 5: View in 3D & Export Flood Layers
- Click **🏔️ Open 3D Flood Visualization** to launch the interactive 3D terrain + satellite + flood viewer in your browser (drag to orbit, scroll to zoom, adjust `Exag` and `Auto-Rise`).
- Click **Export Flood Raster (.tif)...** to save the active flood mask as a GeoTIFF.
- Click **Export Flood Polygon Vector (.geojson / .shp)...** to save smoothed flood polygons as `.geojson`, `.shp`, or `.gpkg` (automatically added to QGIS).

---

## Repository Structure

```text
river-rise-flood-explorer/
├── river_rise_flood_explorer/
│   ├── __init__.py
│   ├── metadata.txt
│   ├── river_flood_plugin.py
│   ├── river_flood_dock.py
│   ├── icon.png
│   └── assets/
│       ├── viewer_3d.html
│       ├── three.min.js
│       └── OrbitControls.js
├── LICENSE
├── .gitignore
└── README.md
```

---

## License & Author

- **Author**: Nikunj Salve (<nksalve.work@gmail.com>)
- **License**: GNU General Public License v3.0 or later (`GPL-3.0-or-later`) — see [LICENSE](LICENSE).
