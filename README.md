# River Level (+1m) Flood Explorer

Universal QGIS 3 plugin for +1m incremental river-level flood simulation on **any DEM** (`.tif`, `.tiff`, `.img`, `.vrt`, `.asc`, or any loaded QGIS raster layer).

## Features
- **Universal DEM & CRS Support**: Works with any geographic or projected DEM.
- **D8 Drainage & HAND**: Priority-Flood depression filling, automatic D8 drainage line extraction, and Height Above Nearest Drainage (HAND) calculation.
- **Esri Satellite Background**: High-resolution Esri World Imagery XYZ basemap with smooth bilinear resampling.
- **+1m Incremental Simulation**: Manual slider (`0m` to `+15m`), `-1m`/`+1m` buttons, and Auto-Rise with configurable speed (`0.5s`–`5s` per `1m`).
- **Exports**: Export flood zones as **GeoTIFF** (`.tif`) or **Polygon Vector** (`.geojson`, `.shp`, `.gpkg`).
- **3D Visualization**: Interactive Three.js 3D terrain & flood viewer with draped satellite imagery.

## Author
Nikunj Salve (<nksalve.work@gmail.com>)
