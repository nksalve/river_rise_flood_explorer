import heapq
import http.server
import io
import json
import math
import os
import socketserver
import tempfile
import threading
import urllib.request
import webbrowser
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from osgeo import gdal, ogr, osr
from PIL import Image
from qgis.PyQt.QtCore import Qt, QTimer, QVariant
from qgis.PyQt.QtGui import QColor, QFont
from qgis.PyQt.QtWidgets import (
    QApplication,
    QComboBox,
    QDockWidget,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)
from qgis.core import (
    QgsBilinearRasterResampler,
    QgsColorRampShader,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsFeature,
    QgsField,
    QgsFillSymbol,
    QgsGeometry,
    QgsGraduatedSymbolRenderer,
    QgsLineSymbol,
    QgsMapLayerProxyModel,
    QgsPointXY,
    QgsProject,
    QgsRasterLayer,
    QgsRasterShader,
    QgsRectangle,
    QgsRendererRange,
    QgsSingleBandPseudoColorRenderer,
    QgsSingleSymbolRenderer,
    QgsVectorLayer,
)
from qgis.gui import QgsMapLayerComboBox


class RiverFloodDockWidget(QDockWidget):
    def __init__(self, iface, parent=None):
        super().__init__("RiverRise 3D: Universal (+1m) Flood Explorer", parent)
        self.iface = iface
        self.setAllowedAreas(Qt.LeftDockWidgetArea | Qt.RightDockWidgetArea)

        self.dem_2d = None
        self.hand_2d = None
        self.valid_mask = None
        self.rec = None
        self.acc = None
        self.is_stream = None
        self.cell_ha = 0.0
        self.dem_title = "DEM"
        self.bounds = None  # [minx, miny, maxx, maxy] in DEM CRS
        self.crs_wkt = None
        self.area_by_m = {}
        self.current_level = 0
        self.flood_layer_id = None
        self.drainage_layer_id = None
        self.ws_layer_id = None
        self.mws_layer_id = None
        self.ws_gpkg = None
        self.mws_gpkg = None
        self.tmp_dir = tempfile.mkdtemp(prefix="qgis_river_flood_")
        self.server = None
        self.server_port = None
        self.auto_timer = QTimer(self)
        self.auto_timer.timeout.connect(self._on_auto_tick)

        self._build_ui()

    def _build_ui(self):
        root = QWidget()
        layout = QVBoxLayout(root)
        layout.setSpacing(10)

        # 1. Universal DEM & Satellite Background group
        grp_data = QGroupBox("Universal DEM & Satellite Background")
        v_data = QVBoxLayout(grp_data)

        btn_sat = QPushButton("Add Esri Satellite Background")
        btn_sat.clicked.connect(self.load_satellite_layer)
        v_data.addWidget(btn_sat)

        lbl_pick = QLabel("Select Loaded DEM Layer in QGIS:")
        lbl_pick.setStyleSheet("font-size: 11px; font-weight: bold;")
        v_data.addWidget(lbl_pick)

        row_layer = QHBoxLayout()
        self.cmb_layer = QgsMapLayerComboBox()
        self.cmb_layer.setFilters(QgsMapLayerProxyModel.RasterLayer)
        btn_run_layer = QPushButton("Analyze")
        btn_run_layer.setStyleSheet("background:#0f766e; color:white; font-weight:bold; padding:4px 10px;")
        btn_run_layer.clicked.connect(self.analyze_selected_qgis_layer)
        row_layer.addWidget(self.cmb_layer, 1)
        row_layer.addWidget(btn_run_layer)
        v_data.addLayout(row_layer)

        btn_dem = QPushButton("Or Browse Any DEM File (.tif)...")
        btn_dem.clicked.connect(self.browse_dem_file)
        v_data.addWidget(btn_dem)

        row_ch = QHBoxLayout()
        row_ch.addWidget(QLabel("Channel Density:"))
        self.cmb_density = QComboBox()
        self.cmb_density.addItems(["High (Fine Tributaries)", "Medium (Standard)", "Main Rivers Only"])
        self.cmb_density.currentIndexChanged.connect(self._on_density_changed)
        row_ch.addWidget(self.cmb_density, 1)
        v_data.addLayout(row_ch)

        row_ws = QHBoxLayout()
        btn_ws = QPushButton("Generate Watersheds & Micro-Watersheds")
        btn_ws.setStyleSheet("background:#b45309; color:white; font-weight:bold; padding:5px;")
        btn_ws.clicked.connect(self.generate_watersheds)
        btn_ws_exp = QPushButton("Export...")
        btn_ws_exp.clicked.connect(self.export_watersheds)
        row_ws.addWidget(btn_ws, 1)
        row_ws.addWidget(btn_ws_exp)
        v_data.addLayout(row_ws)

        self.lbl_source = QLabel("Select any DEM layer or browse a .tif file to begin.")
        self.lbl_source.setWordWrap(True)
        self.lbl_source.setStyleSheet("color: #64748b; font-size: 11px;")
        v_data.addWidget(self.lbl_source)
        layout.addWidget(grp_data)

        # 2. River Level Control group
        grp_lvl = QGroupBox("River Water Level Increase (+1m)")
        v_lvl = QVBoxLayout(grp_lvl)

        row_top = QHBoxLayout()
        self.lbl_level = QLabel("+0 m")
        f_lvl = QFont()
        f_lvl.setPointSize(16)
        f_lvl.setBold(True)
        self.lbl_level.setFont(f_lvl)
        self.lbl_badge = QLabel("NORMAL")
        self.lbl_badge.setAlignment(Qt.AlignCenter)
        self.lbl_badge.setStyleSheet(
            "background:#064e3b; color:#6ee7b7; padding:4px 8px; border-radius:4px; font-weight:bold;"
        )
        row_top.addWidget(self.lbl_level)
        row_top.addStretch()
        row_top.addWidget(self.lbl_badge)
        v_lvl.addLayout(row_top)

        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(0, 15)
        self.slider.setValue(0)
        self.slider.valueChanged.connect(self.set_level)
        v_lvl.addWidget(self.slider)

        row_pm = QHBoxLayout()
        btn_minus = QPushButton("- 1 m")
        btn_minus.clicked.connect(lambda: self.set_level(self.current_level - 1))
        btn_plus = QPushButton("+ 1 m River Rise")
        btn_plus.setStyleSheet("background:#2563eb; color:white; font-weight:bold; padding:5px;")
        btn_plus.clicked.connect(lambda: self.set_level(self.current_level + 1))
        row_pm.addWidget(btn_minus)
        row_pm.addWidget(btn_plus)
        v_lvl.addLayout(row_pm)

        row_auto = QHBoxLayout()
        self.btn_auto = QPushButton("▶ Auto-Rise")
        self.btn_auto.clicked.connect(self.toggle_auto)
        self.cmb_speed = QComboBox()
        self.cmb_speed.addItems(["0.5s / 1m", "1s / 1m", "2s / 1m", "3s / 1m", "5s / 1m"])
        self.cmb_speed.setCurrentIndex(1)
        self.cmb_speed.currentIndexChanged.connect(self._update_auto_interval)
        btn_reset = QPushButton("Reset")
        btn_reset.clicked.connect(self.reset_level)
        row_auto.addWidget(self.btn_auto)
        row_auto.addWidget(self.cmb_speed)
        row_auto.addWidget(btn_reset)
        v_lvl.addLayout(row_auto)

        layout.addWidget(grp_lvl)

        # 3. Stats group
        grp_stats = QGroupBox("Flooded Area & +1m Growth")
        v_stats = QVBoxLayout(grp_stats)
        self.lbl_total = QLabel("Total Flooded: 0 ha (0.00 km²)")
        self.lbl_inc = QLabel("Increased by Last +1m: +0 ha (+0.00 km²)")
        self.lbl_inc.setStyleSheet("color:#0284c7; font-weight:bold;")
        v_stats.addWidget(self.lbl_total)
        v_stats.addWidget(self.lbl_inc)

        btn_export = QPushButton("Export Flood Raster (.tif)...")
        btn_export.clicked.connect(self.export_flood_tif)
        v_stats.addWidget(btn_export)

        btn_export_vec = QPushButton("Export Flood Polygon Vector (.geojson / .shp)...")
        btn_export_vec.setStyleSheet("background:#0284c7; color:white; font-weight:bold; padding:5px;")
        btn_export_vec.clicked.connect(self.export_flood_vector)
        v_stats.addWidget(btn_export_vec)

        btn_3d = QPushButton("🏔️ Open 3D Flood Visualization")
        btn_3d.setStyleSheet("background:#7c3aed; color:white; font-weight:bold; padding:6px;")
        btn_3d.clicked.connect(self.open_3d_viewer)
        v_stats.addWidget(btn_3d)
        layout.addWidget(grp_stats)

        layout.addStretch()
        self.setWidget(root)

    def load_satellite_layer(self):
        proj = QgsProject.instance()
        for lyr in proj.mapLayers().values():
            if lyr.name() == "Esri Satellite":
                return
        sat_uri = (
            "type=xyz&url=https://server.arcgisonline.com/ArcGIS/rest/services/"
            "World_Imagery/MapServer/tile/%7Bz%7D/%7By%7D/%7Bx%7D&zmax=19&zmin=0"
        )
        sat_layer = QgsRasterLayer(sat_uri, "Esri Satellite", "wms")
        if sat_layer.isValid():
            rf = sat_layer.resampleFilter()
            rf.setZoomedInResampler(QgsBilinearRasterResampler())
            rf.setZoomedOutResampler(QgsBilinearRasterResampler())
            proj.addMapLayer(sat_layer)
        else:
            QMessageBox.warning(self, "Satellite Layer", "Could not load Esri Satellite XYZ layer.")

    def analyze_selected_qgis_layer(self):
        layer = self.cmb_layer.currentLayer()
        if layer is None or not isinstance(layer, QgsRasterLayer):
            QMessageBox.information(self, "No DEM Selected", "Please select a local DEM raster layer or browse a .tif file.")
            return
        if layer.providerType() != "gdal":
            QMessageBox.warning(self, "Unsupported Layer", "Please select a local file-based DEM raster (not a web/XYZ layer).")
            return
        src_path = layer.source().split("|")[0]
        self.process_dem_file(src_path)

    def browse_dem_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Select Any DEM Raster", "", "Raster Files (*.tif *.tiff *.img *.vrt *.asc);;All Files (*)"
        )
        if path:
            self.process_dem_file(path)

    def process_dem_file(self, path):
        ds = gdal.Open(path)
        if ds is None:
            QMessageBox.critical(self, "Error", f"Failed to open DEM with GDAL:\n{path}")
            return

        gt = ds.GetGeoTransform()
        crs_wkt = ds.GetProjection()
        if not crs_wkt:
            srs = osr.SpatialReference()
            srs.ImportFromEPSG(4326)
            crs_wkt = srs.ExportToWkt()

        band = ds.GetRasterBand(1)
        raw_w, raw_h = ds.RasterXSize, ds.RasterYSize
        scale = min(1.0, 380.0 / float(max(raw_w, raw_h)))
        w = max(32, int(round(raw_w * scale)))
        h = max(32, int(round(raw_h * scale)))

        dem = band.ReadAsArray(buf_xsize=w, buf_ysize=h, resample_alg=gdal.GRA_Bilinear).astype(np.float32)
        nd = band.GetNoDataValue()
        ds = None

        px_w = abs(gt[1]) * (raw_w / float(w))
        px_h = abs(gt[5]) * (raw_h / float(h))
        minx = gt[0]
        maxy = gt[3]
        maxx = minx + w * px_w
        miny = maxy - h * px_h

        valid = np.isfinite(dem) & (dem > -1000.0) & (dem < 9000.0)
        if nd is not None:
            valid &= dem != nd

        if not np.any(valid):
            QMessageBox.critical(self, "Invalid DEM", "No valid elevation pixels found in this DEM.")
            return

        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            # Compute Priority-Flood D8 flow direction, accumulation, drainage lines, and HAND
            hand, is_stream, rec, acc = self._compute_d8_hand(dem, valid, px_w, px_h)
        finally:
            QApplication.restoreOverrideCursor()

        self.dem_2d = np.where(valid, dem, float(np.nanmin(dem[valid]))).astype(np.float32)
        self.hand_2d = hand
        self.valid_mask = valid
        self.rec = rec
        self.acc = acc
        self.is_stream = is_stream
        self.dem_title = os.path.basename(path)
        self.bounds = [minx, miny, maxx, maxy]
        self.crs_wkt = crs_wkt

        # Compute cell area in hectares using DEM's actual CRS
        srs = osr.SpatialReference(wkt=crs_wkt)
        if srs.IsGeographic():
            lat_c = (miny + maxy) / 2.0
            cell_m_x = px_w * 111320.0 * math.cos(math.radians(lat_c))
            cell_m_y = px_h * 110540.0
        else:
            lin = srs.GetLinearUnits() or 1.0
            cell_m_x = px_w * lin
            cell_m_y = px_h * lin
        cell_ha = (cell_m_x * cell_m_y) / 10000.0
        self.cell_ha = cell_ha
        self.area_by_m = {str(m): round(float(np.sum(valid & (hand <= m))) * cell_ha, 1) for m in range(16)}

        # Add extracted drainage lines as a QGIS vector layer
        self._add_drainage_layer(is_stream, rec, acc, w, h, minx, maxy, px_w, px_h, crs_wkt)

        self.lbl_source.setText(f"Active DEM: {os.path.basename(path)} ({w}x{h})")
        self.set_level(self.current_level)
        self._zoom_to_dem()

    def _get_density_factor(self):
        idx = self.cmb_density.currentIndex()
        return [0.001, 0.0025, 0.006][idx] if 0 <= idx < 3 else 0.001

    def _on_density_changed(self):
        if self.acc is None or self.valid_mask is None or self.dem_2d is None:
            return
        h, w = self.dem_2d.shape
        n = w * h
        valid_flat = self.valid_mask.ravel()
        thresh = max(10, int(np.sum(valid_flat) * self._get_density_factor()))
        self.is_stream = valid_flat & (self.acc >= thresh)

        drain_rec = self.rec.copy()
        drain_rec[self.is_stream] = np.arange(n, dtype=np.int32)[self.is_stream]
        for _ in range(20):
            drain_rec = drain_rec[drain_rec]
        fill_val = float(np.nanmax(self.dem_2d)) + 50.0
        z_raw_flat = np.where(valid_flat, self.dem_2d.ravel(), fill_val)
        hand_flat = np.where(valid_flat, np.maximum(0.0, z_raw_flat - z_raw_flat[drain_rec]), 99.0)
        self.hand_2d = hand_flat.reshape((h, w)).astype(np.float32)
        self.area_by_m = {str(m): round(float(np.sum(self.valid_mask & (self.hand_2d <= m))) * self.cell_ha, 1) for m in range(16)}

        minx, miny, maxx, maxy = self.bounds
        px_w = (maxx - minx) / float(w)
        px_h = (maxy - miny) / float(h)
        self._add_drainage_layer(self.is_stream, self.rec, self.acc, w, h, minx, maxy, px_w, px_h, self.crs_wkt)
        self.set_level(self.current_level)

    def _compute_d8_hand(self, dem, valid, px_w, px_h):
        h, w = dem.shape
        n = w * h

        # Priority-Flood depression filling (with tiny eps so flat valleys drain cleanly)
        z_fill = np.where(valid, dem, -9999.0).astype(np.float64)
        visited = ~valid
        pq = []
        for r in range(h):
            for c in range(w):
                if not valid[r, c]:
                    continue
                if r == 0 or r == h - 1 or c == 0 or c == w - 1 or not (
                    valid[r - 1, c] and valid[r + 1, c] and valid[r, c - 1] and valid[r, c + 1]
                ):
                    visited[r, c] = True
                    heapq.heappush(pq, (z_fill[r, c], r, c))

        eps = 1e-4
        offsets = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]
        while pq:
            elev, r, c = heapq.heappop(pq)
            for dr, dc in offsets:
                nr, nc = r + dr, c + dc
                if 0 <= nr < h and 0 <= nc < w and not visited[nr, nc]:
                    visited[nr, nc] = True
                    ne = z_fill[nr, nc]
                    if ne <= elev:
                        ne = elev + eps
                        z_fill[nr, nc] = ne
                    heapq.heappush(pq, (ne, nr, nc))

        # D8 steepest descent receiver on hydrologically filled DEM
        dists = [
            math.hypot(px_w, px_h), px_h, math.hypot(px_w, px_h),
            px_w, px_w,
            math.hypot(px_w, px_h), px_h, math.hypot(px_w, px_h),
        ]

        best_slope = np.zeros((h, w), dtype=np.float64)
        rec_2d = np.arange(n, dtype=np.int32).reshape((h, w))

        for (dr, dc), dist in zip(offsets, dists):
            r0 = max(0, -dr); r1 = min(h, h - dr)
            c0 = max(0, -dc); c1 = min(w, w - dc)
            nr0 = max(0, dr); nr1 = min(h, h + dr)
            nc0 = max(0, dc); nc1 = min(w, w + dc)

            dz = (z_fill[r0:r1, c0:c1] - z_fill[nr0:nr1, nc0:nc1]) / dist
            nbr_valid = valid[nr0:nr1, nc0:nc1]
            better = nbr_valid & (dz > best_slope[r0:r1, c0:c1])
            best_slope[r0:r1, c0:c1] = np.where(better, dz, best_slope[r0:r1, c0:c1])
            nbr_idx = (np.arange(nr0, nr1)[:, None] * w + np.arange(nc0, nc1)[None, :]).astype(np.int32)
            rec_2d[r0:r1, c0:c1] = np.where(better, nbr_idx, rec_2d[r0:r1, c0:c1])

        rec = rec_2d.ravel()
        valid_flat = valid.ravel()
        rec[~valid_flat] = np.arange(n, dtype=np.int32)[~valid_flat]

        # Flow accumulation in descending elevation order
        acc = np.where(valid_flat, 1, 0).astype(np.int32)
        for i in np.argsort(-z_fill.ravel()):
            if not valid_flat[i]:
                continue
            r = rec[i]
            if r != i:
                acc[r] += acc[i]

        thresh = max(10, int(np.sum(valid_flat) * self._get_density_factor()))
        is_stream = valid_flat & (acc >= thresh)

        # Pointer-jumping to propagate each cell's drainage outlet elevation (true HAND)
        drain_rec = rec.copy()
        drain_rec[is_stream] = np.arange(n, dtype=np.int32)[is_stream]
        for _ in range(20):
            drain_rec = drain_rec[drain_rec]

        fill_val = float(np.nanmax(dem[valid])) + 50.0
        z_raw_flat = np.where(valid_flat, dem.ravel(), fill_val)
        hand_flat = np.where(valid_flat, np.maximum(0.0, z_raw_flat - z_raw_flat[drain_rec]), 99.0)
        return hand_flat.reshape((h, w)).astype(np.float32), is_stream, rec, acc

    def _add_drainage_layer(self, is_stream, rec, acc, w, h, minx, maxy, px_w, px_h, crs_wkt):
        proj = QgsProject.instance()
        if self.drainage_layer_id and proj.mapLayer(self.drainage_layer_id):
            proj.removeMapLayer(self.drainage_layer_id)
            self.drainage_layer_id = None

        crs = QgsCoordinateReferenceSystem()
        crs.createFromWkt(crs_wkt)
        uri = f"LineString?crs={crs.authid() or 'EPSG:4326'}"
        v_layer = QgsVectorLayer(uri, "Drainage Lines", "memory")
        if crs.isValid():
            v_layer.setCrs(crs)

        pr = v_layer.dataProvider()
        pr.addAttributes([QgsField("id", QVariant.Int), QgsField("acc", QVariant.Int)])
        v_layer.updateFields()

        # Trace continuous polylines from stream headwaters/junctions downstream
        stream_indices = np.where(is_stream)[0]
        in_deg = np.zeros(w * h, dtype=np.int32)
        for i in stream_indices:
            r = int(rec[i])
            if r != i and is_stream[r]:
                in_deg[r] += 1

        feats = []
        fid = 0
        for i in stream_indices:
            if in_deg[i] == 0 or in_deg[i] > 1:
                pts = []
                cur = int(i)
                max_acc = int(acc[cur])
                while True:
                    rr, cc = divmod(cur, w)
                    pts.append(QgsPointXY(minx + (cc + 0.5) * px_w, maxy - (rr + 0.5) * px_h))
                    if int(acc[cur]) > max_acc:
                        max_acc = int(acc[cur])
                    nxt = int(rec[cur])
                    if nxt == cur or not is_stream[nxt]:
                        break
                    cur = nxt
                    if in_deg[cur] > 1:
                        rr2, cc2 = divmod(cur, w)
                        pts.append(QgsPointXY(minx + (cc2 + 0.5) * px_w, maxy - (rr2 + 0.5) * px_h))
                        break
                if len(pts) >= 2:
                    feat = QgsFeature()
                    feat.setGeometry(QgsGeometry.fromPolylineXY(pts))
                    feat.setAttributes([fid, max_acc])
                    feats.append(feat)
                    fid += 1

        pr.addFeatures(feats)
        v_layer.updateExtents()
        max_global = max(100, int(acc.max()))
        t1 = max(20, int(max_global * 0.05))
        t2 = max(t1 + 1, int(max_global * 0.25))
        ranges = [
            QgsRendererRange(0, t1, QgsLineSymbol.createSimple({"color": "#38bdf8", "width": "0.35"}), "Tributaries"),
            QgsRendererRange(t1, t2, QgsLineSymbol.createSimple({"color": "#0ea5e9", "width": "0.7"}), "Streams"),
            QgsRendererRange(t2, max_global + 1, QgsLineSymbol.createSimple({"color": "#0284c7", "width": "1.15"}), "Main River"),
        ]
        v_layer.setRenderer(QgsGraduatedSymbolRenderer("acc", ranges))
        proj.addMapLayer(v_layer)
        self.drainage_layer_id = v_layer.id()

    def _polygonize_zones(self, id_grid, gpkg_path, layer_name, id_field):
        h, w = id_grid.shape
        minx, miny, maxx, maxy = self.bounds
        px_w = (maxx - minx) / float(w)
        px_h = (maxy - miny) / float(h)

        if os.path.exists(gpkg_path):
            try:
                ogr.GetDriverByName("GPKG").DeleteDataSource(gpkg_path)
            except Exception:
                pass

        mem_drv = gdal.GetDriverByName("MEM")
        mem_ds = mem_drv.Create("", w, h, 1, gdal.GDT_Int32)
        mem_ds.SetGeoTransform((minx, px_w, 0.0, maxy, 0.0, -px_h))
        mem_ds.SetProjection(self.crs_wkt)
        src_band = mem_ds.GetRasterBand(1)
        src_band.SetNoDataValue(0)
        src_band.WriteArray(id_grid.astype(np.int32))

        srs = osr.SpatialReference()
        srs.ImportFromWkt(self.crs_wkt)
        vec_ds = ogr.GetDriverByName("GPKG").CreateDataSource(gpkg_path)
        dst_layer = vec_ds.CreateLayer(layer_name, srs=srs, geom_type=ogr.wkbPolygon)
        dst_layer.CreateField(ogr.FieldDefn(id_field, ogr.OFTInteger))
        dst_layer.CreateField(ogr.FieldDefn("area_ha", ogr.OFTReal))

        gdal.Polygonize(src_band, src_band, dst_layer, 0, [], callback=None)

        counts = dict(zip(*np.unique(id_grid[id_grid > 0], return_counts=True)))
        for feat in dst_layer:
            zid = int(feat.GetField(id_field) or 0)
            feat.SetField("area_ha", round(float(counts.get(zid, 0)) * self.cell_ha, 2))
            dst_layer.SetFeature(feat)
        vec_ds = None
        mem_ds = None

    def generate_watersheds(self):
        if self.rec is None or self.valid_mask is None or self.is_stream is None:
            QMessageBox.information(self, "Watersheds", "Please analyze a DEM first.")
            return

        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            h, w = self.dem_2d.shape
            n = w * h
            valid_flat = self.valid_mask.ravel()

            # 1. Macro Watersheds (draining to basin outlets)
            ws_ptr = self.rec.copy()
            for _ in range(20):
                ws_ptr = ws_ptr[ws_ptr]
            ws_raw = np.where(valid_flat, ws_ptr + 1, 0)
            u_ws, c_ws = np.unique(ws_raw[ws_raw > 0], return_counts=True)
            keep_ws = set(u_ws[c_ws >= 50].tolist())
            ws_map = {old: idx + 1 for idx, old in enumerate(sorted(keep_ws))}
            ws_grid = np.zeros(n, dtype=np.int32)
            for old, new_id in ws_map.items():
                ws_grid[ws_raw == old] = new_id
            ws_grid = ws_grid.reshape((h, w))

            # 2. Micro-Watersheds (pour points at stream junctions + outlets)
            stream_idx = np.where(self.is_stream)[0]
            in_deg = np.zeros(n, dtype=np.int32)
            for i in stream_idx:
                r = int(self.rec[i])
                if r != i and self.is_stream[r]:
                    in_deg[r] += 1
            mws_pour = self.is_stream & (
                (in_deg > 1) | (self.rec == np.arange(n)) | (~self.is_stream[self.rec])
            )
            mws_ptr = self.rec.copy()
            mws_ptr[mws_pour] = np.arange(n, dtype=np.int32)[mws_pour]
            for _ in range(20):
                mws_ptr = mws_ptr[mws_ptr]
            mws_raw = np.where(valid_flat, mws_ptr + 1, 0)
            u_mws, c_mws = np.unique(mws_raw[mws_raw > 0], return_counts=True)
            keep_mws = set(u_mws[c_mws >= 15].tolist())
            mws_map = {old: idx + 1 for idx, old in enumerate(sorted(keep_mws))}
            mws_grid = np.zeros(n, dtype=np.int32)
            for old, new_id in mws_map.items():
                mws_grid[mws_raw == old] = new_id
            mws_grid = mws_grid.reshape((h, w))

            self.ws_gpkg = os.path.join(self.tmp_dir, "watersheds.gpkg")
            self.mws_gpkg = os.path.join(self.tmp_dir, "micro_watersheds.gpkg")
            self._polygonize_zones(ws_grid, self.ws_gpkg, "watersheds", "ws_id")
            self._polygonize_zones(mws_grid, self.mws_gpkg, "micro_watersheds", "mws_id")

            proj = QgsProject.instance()
            for old_id in (self.ws_layer_id, self.mws_layer_id):
                if old_id and proj.mapLayer(old_id):
                    proj.removeMapLayer(old_id)

            mws_lyr = QgsVectorLayer(self.mws_gpkg, f"Micro-Watersheds ({len(mws_map)})", "ogr")
            if mws_lyr.isValid():
                sym_m = QgsFillSymbol.createSimple({"color": "transparent", "outline_color": "#10b981", "outline_width": "0.4"})
                mws_lyr.setRenderer(QgsSingleSymbolRenderer(sym_m))
                proj.addMapLayer(mws_lyr)
                self.mws_layer_id = mws_lyr.id()

            ws_lyr = QgsVectorLayer(self.ws_gpkg, f"Watersheds ({len(ws_map)})", "ogr")
            if ws_lyr.isValid():
                sym_w = QgsFillSymbol.createSimple({"color": "transparent", "outline_color": "#f59e0b", "outline_width": "0.9"})
                ws_lyr.setRenderer(QgsSingleSymbolRenderer(sym_w))
                proj.addMapLayer(ws_lyr)
                self.ws_layer_id = ws_lyr.id()

            self.iface.mapCanvas().refresh()
            self.lbl_source.setText(
                f"Active DEM: {self.dem_title} | {len(ws_map)} Watersheds, {len(mws_map)} Micro-Watersheds"
            )
        finally:
            QApplication.restoreOverrideCursor()

    def export_watersheds(self):
        if not self.ws_gpkg or not os.path.exists(self.ws_gpkg):
            self.generate_watersheds()
        if not self.ws_gpkg or not os.path.exists(self.ws_gpkg):
            return
        out_dir = QFileDialog.getExistingDirectory(self, "Select Folder to Export Watersheds & Micro-Watersheds")
        if not out_dir:
            return
        import shutil
        ws_out = os.path.join(out_dir, "watersheds.gpkg")
        mws_out = os.path.join(out_dir, "micro_watersheds.gpkg")
        shutil.copy2(self.ws_gpkg, ws_out)
        shutil.copy2(self.mws_gpkg, mws_out)
        QMessageBox.information(self, "Exported", f"Saved:\n{ws_out}\n{mws_out}")

    def _zoom_to_dem(self):
        if not self.bounds or not self.crs_wkt:
            return
        canvas = self.iface.mapCanvas()
        dem_crs = QgsCoordinateReferenceSystem()
        dem_crs.createFromWkt(self.crs_wkt)
        rect = QgsRectangle(self.bounds[0], self.bounds[1], self.bounds[2], self.bounds[3])
        canvas_crs = canvas.mapSettings().destinationCrs()
        if dem_crs.isValid() and canvas_crs.isValid() and dem_crs != canvas_crs:
            xform = QgsCoordinateTransform(dem_crs, canvas_crs, QgsProject.instance())
            rect = xform.transformBoundingBox(rect)
        canvas.setExtent(rect)
        canvas.refresh()

    def set_level(self, lvl):
        lvl = max(0, min(15, int(lvl)))
        self.current_level = lvl
        if self.slider.value() != lvl:
            self.slider.blockSignals(True)
            self.slider.setValue(lvl)
            self.slider.blockSignals(False)

        self.lbl_level.setText(f"+{lvl} m")
        if lvl >= 5:
            self.lbl_badge.setStyleSheet("background:#7f1d1d;color:#fecaca;padding:4px 8px;border-radius:4px;font-weight:bold;")
            self.lbl_badge.setText("HFL EXCEEDED")
        elif lvl >= 3:
            self.lbl_badge.setStyleSheet("background:#7c2d12;color:#fed7aa;padding:4px 8px;border-radius:4px;font-weight:bold;")
            self.lbl_badge.setText("DANGER LEVEL")
        elif lvl >= 2:
            self.lbl_badge.setStyleSheet("background:#713f12;color:#fef08a;padding:4px 8px;border-radius:4px;font-weight:bold;")
            self.lbl_badge.setText("LOW FLOOD (LFL)")
        else:
            self.lbl_badge.setStyleSheet("background:#064e3b;color:#6ee7b7;padding:4px 8px;border-radius:4px;font-weight:bold;")
            self.lbl_badge.setText("NORMAL")

        tot_ha = float(self.area_by_m.get(str(lvl), 0.0))
        prev_ha = float(self.area_by_m.get(str(lvl - 1), 0.0)) if lvl > 0 else 0.0
        inc_ha = max(0.0, tot_ha - prev_ha)
        self.lbl_total.setText(f"Total Flooded: {tot_ha:,.1f} ha ({tot_ha / 100.0:.2f} km²)")
        self.lbl_inc.setText(f"Increased by Last +1m: +{inc_ha:,.1f} ha (+{inc_ha / 100.0:.2f} km²)")

        self._render_flood_layer(lvl)

    def _get_smooth_flood_mask(self, lvl):
        from scipy.ndimage import gaussian_filter, zoom as nd_zoom
        h, w = self.hand_2d.shape
        scale = 2.0 if max(h, w) <= 600 else 1.0
        if scale > 1.0:
            hand_s = nd_zoom(self.hand_2d, scale, order=1)
        else:
            hand_s = self.hand_2d.copy()
        # Lightly smooth only valid floodable terrain (< 50m) so edges are curved, not blocky
        valid_h = hand_s < 80.0
        if np.any(valid_h):
            hand_s = np.where(valid_h, gaussian_filter(np.where(valid_h, hand_s, 20.0), sigma=0.75), 99.0)
        out = np.zeros(hand_s.shape, dtype=np.uint8)
        mask_all = hand_s <= lvl
        mask_new = mask_all & (hand_s > (lvl - 1))
        out[mask_all] = 2
        out[mask_new] = 1
        return out

    def _render_flood_layer(self, lvl):
        proj = QgsProject.instance()
        if self.flood_layer_id and proj.mapLayer(self.flood_layer_id):
            proj.removeMapLayer(self.flood_layer_id)
            self.flood_layer_id = None

        if self.hand_2d is None or lvl <= 0:
            self.iface.mapCanvas().refresh()
            return

        out = self._get_smooth_flood_mask(lvl)

        tif_path = os.path.join(self.tmp_dir, f"flood_lvl_{lvl}.tif")
        self._write_geotiff(tif_path, out)

        rlayer = QgsRasterLayer(tif_path, f"Flood Zone (+{lvl}m)")
        if not rlayer.isValid():
            return

        shader = QgsRasterShader()
        ramp = QgsColorRampShader()
        ramp.setColorRampType(QgsColorRampShader.Exact)
        ramp.setColorRampItemList([
            QgsColorRampShader.ColorRampItem(1, QColor(56, 189, 248, 215), "Newly Submerged (+1m)"),
            QgsColorRampShader.ColorRampItem(2, QColor(29, 78, 216, 205), "Previously Submerged"),
        ])
        shader.setRasterShaderFunction(ramp)
        renderer = QgsSingleBandPseudoColorRenderer(rlayer.dataProvider(), 1, shader)
        rlayer.setRenderer(renderer)
        rf = rlayer.resampleFilter()
        rf.setZoomedInResampler(QgsBilinearRasterResampler())
        rf.setZoomedOutResampler(QgsBilinearRasterResampler())

        proj.addMapLayer(rlayer)
        self.flood_layer_id = rlayer.id()
        self.iface.mapCanvas().refresh()

    def _write_geotiff(self, path, arr):
        h, w = arr.shape
        minx, miny, maxx, maxy = self.bounds
        px_w = (maxx - minx) / float(w)
        px_h = (maxy - miny) / float(h)
        drv = gdal.GetDriverByName("GTiff")
        ds = drv.Create(path, w, h, 1, gdal.GDT_Byte, options=["COMPRESS=LZW"])
        ds.SetGeoTransform((minx, px_w, 0.0, maxy, 0.0, -px_h))
        ds.SetProjection(self.crs_wkt)
        band = ds.GetRasterBand(1)
        band.SetNoDataValue(0)
        band.WriteArray(arr)
        ds.FlushCache()
        ds = None

    def export_flood_tif(self):
        if self.hand_2d is None or self.current_level <= 0:
            QMessageBox.information(self, "Export", "Increase river level above 0m first.")
            return
        out_path, _ = QFileDialog.getSaveFileName(
            self, "Save Flood Zone GeoTIFF", f"flood_plus_{self.current_level}m.tif", "GeoTIFF (*.tif)"
        )
        if not out_path:
            return
        out = self._get_smooth_flood_mask(self.current_level)
        self._write_geotiff(out_path, out)
        QMessageBox.information(self, "Exported", f"Saved flood zone GeoTIFF to:\n{out_path}")

    def export_flood_vector(self):
        if self.hand_2d is None or self.current_level <= 0:
            QMessageBox.information(self, "Export Polygon", "Increase river level above 0m first.")
            return
        out_path, _ = QFileDialog.getSaveFileName(
            self,
            "Save Flood Polygon Vector",
            f"flood_polygons_plus_{self.current_level}m.geojson",
            "GeoJSON (*.geojson);;ESRI Shapefile (*.shp);;GeoPackage (*.gpkg)",
        )
        if not out_path:
            return

        ext = os.path.splitext(out_path)[1].lower()
        drv_name = {".geojson": "GeoJSON", ".shp": "ESRI Shapefile", ".gpkg": "GPKG"}.get(ext, "GeoJSON")
        if os.path.exists(out_path):
            try:
                ogr.GetDriverByName(drv_name).DeleteDataSource(out_path)
            except Exception:
                pass

        out = self._get_smooth_flood_mask(self.current_level)
        h, w = out.shape
        minx, miny, maxx, maxy = self.bounds
        px_w = (maxx - minx) / float(w)
        px_h = (maxy - miny) / float(h)

        mem_drv = gdal.GetDriverByName("MEM")
        mem_ds = mem_drv.Create("", w, h, 1, gdal.GDT_Byte)
        mem_ds.SetGeoTransform((minx, px_w, 0.0, maxy, 0.0, -px_h))
        mem_ds.SetProjection(self.crs_wkt)
        src_band = mem_ds.GetRasterBand(1)
        src_band.SetNoDataValue(0)
        src_band.WriteArray(out)

        srs = osr.SpatialReference()
        srs.ImportFromWkt(self.crs_wkt)

        vec_drv = ogr.GetDriverByName(drv_name)
        vec_ds = vec_drv.CreateDataSource(out_path)
        dst_layer = vec_ds.CreateLayer(f"flood_plus_{self.current_level}m", srs=srs, geom_type=ogr.wkbPolygon)
        dst_layer.CreateField(ogr.FieldDefn("zone_val", ogr.OFTInteger))
        dst_layer.CreateField(ogr.FieldDefn("level_m", ogr.OFTInteger))
        dst_layer.CreateField(ogr.FieldDefn("zone_type", ogr.OFTString))

        gdal.Polygonize(src_band, src_band, dst_layer, 0, [], callback=None)

        # Populate attributes on polygonized features
        for feat in dst_layer:
            zv = feat.GetField("zone_val")
            feat.SetField("level_m", int(self.current_level))
            feat.SetField("zone_type", "Newly Submerged (+1m)" if zv == 1 else "Previously Submerged")
            dst_layer.SetFeature(feat)

        vec_ds = None
        mem_ds = None

        vlayer = QgsVectorLayer(out_path, f"Flood Polygons (+{self.current_level}m)", "ogr")
        if vlayer.isValid():
            QgsProject.instance().addMapLayer(vlayer)
        QMessageBox.information(self, "Exported", f"Saved flood polygon vector file to:\n{out_path}")

    def _get_speed_ms(self):
        text = self.cmb_speed.currentText().split("s")[0]
        return int(float(text) * 1000)

    def _update_auto_interval(self):
        if self.auto_timer.isActive():
            self.auto_timer.setInterval(self._get_speed_ms())

    def toggle_auto(self):
        if self.auto_timer.isActive():
            self.stop_auto()
        else:
            if self.current_level >= 15:
                self.set_level(0)
            self.btn_auto.setText("⏹ Pause")
            self.auto_timer.start(self._get_speed_ms())

    def stop_auto(self):
        if self.auto_timer.isActive():
            self.auto_timer.stop()
        self.btn_auto.setText("▶ Auto-Rise")

    def reset_level(self):
        self.stop_auto()
        self.set_level(0)

    def _on_auto_tick(self):
        if self.current_level >= 15:
            self.stop_auto()
            return
        self.set_level(self.current_level + 1)

    def _ensure_server(self):
        if self.server is not None:
            return
        assets_dir = os.path.join(os.path.dirname(__file__), "assets")
        tmp_dir = self.tmp_dir

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                path = self.path.split("?")[0].lstrip("/")
                if not path:
                    path = "viewer_3d.html"
                cand_tmp = os.path.join(tmp_dir, path)
                cand_ast = os.path.join(assets_dir, path)
                target = cand_tmp if os.path.isfile(cand_tmp) else (cand_ast if os.path.isfile(cand_ast) else None)
                if not target:
                    self.send_error(404)
                    return
                ext = os.path.splitext(target)[1].lower()
                ctype = {
                    ".html": "text/html; charset=utf-8",
                    ".js": "application/javascript",
                    ".json": "application/json",
                    ".jpg": "image/jpeg",
                }.get(ext, "application/octet-stream")
                with open(target, "rb") as f:
                    data = f.read()
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, format, *args):
                pass

        class ThreadingServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
            daemon_threads = True

        self.server = ThreadingServer(("127.0.0.1", 0), Handler)
        self.server_port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop_server(self):
        if self.server is not None:
            try:
                self.server.shutdown()
                self.server.server_close()
            except Exception:
                pass
            self.server = None
            self.server_port = None

    def _fetch_sat_texture(self, out_path):
        dem_crs = QgsCoordinateReferenceSystem()
        dem_crs.createFromWkt(self.crs_wkt)
        wgs84 = QgsCoordinateReferenceSystem("EPSG:4326")
        rect = QgsRectangle(self.bounds[0], self.bounds[1], self.bounds[2], self.bounds[3])
        if dem_crs.isValid() and dem_crs != wgs84:
            rect = QgsCoordinateTransform(dem_crs, wgs84, QgsProject.instance()).transformBoundingBox(rect)
        minx, miny, maxx, maxy = rect.xMinimum(), rect.yMinimum(), rect.xMaximum(), rect.yMaximum()
        if maxx <= minx or maxy <= miny:
            return False

        def lonlat_to_tile_px(lon, lat, z):
            n = 2.0 ** z
            x = (lon + 180.0) / 360.0 * n * 256.0
            lat_rad = math.radians(max(-85.05, min(85.05, lat)))
            y = (1.0 - math.asinh(math.tan(lat_rad)) / math.pi) / 2.0 * n * 256.0
            return x, y

        zoom = 13
        for z in range(9, 18):
            x0, _ = lonlat_to_tile_px(minx, maxy, z)
            x1, _ = lonlat_to_tile_px(maxx, miny, z)
            zoom = z
            if (x1 - x0) >= 2048:
                break

        px0, py0 = lonlat_to_tile_px(minx, maxy, zoom)
        px1, py1 = lonlat_to_tile_px(maxx, miny, zoom)
        tx0, ty0 = int(math.floor(px0 / 256.0)), int(math.floor(py0 / 256.0))
        tx1, ty1 = int(math.floor((px1 - 1e-6) / 256.0)), int(math.floor((py1 - 1e-6) / 256.0))
        while (tx1 - tx0 + 1) * (ty1 - ty0 + 1) > 100 and zoom > 8:
            zoom -= 1
            px0, py0 = lonlat_to_tile_px(minx, maxy, zoom)
            px1, py1 = lonlat_to_tile_px(maxx, miny, zoom)
            tx0, ty0 = int(math.floor(px0 / 256.0)), int(math.floor(py0 / 256.0))
            tx1, ty1 = int(math.floor((px1 - 1e-6) / 256.0)), int(math.floor((py1 - 1e-6) / 256.0))

        cols, rows = tx1 - tx0 + 1, ty1 - ty0 + 1
        canvas = Image.new("RGB", (cols * 256, rows * 256), (34, 48, 38))

        def fetch_tile(args):
            tx, ty = args
            url = f"https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{zoom}/{ty}/{tx}"
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            try:
                with urllib.request.urlopen(req, timeout=6) as resp:
                    return tx, ty, Image.open(io.BytesIO(resp.read())).convert("RGB")
            except Exception:
                return tx, ty, None

        coords = [(tx, ty) for ty in range(ty0, ty1 + 1) for tx in range(tx0, tx1 + 1)]
        with ThreadPoolExecutor(max_workers=12) as pool:
            for tx, ty, im in pool.map(fetch_tile, coords):
                if im is not None:
                    canvas.paste(im, ((tx - tx0) * 256, (ty - ty0) * 256))

        cx0 = max(0, int(round(px0 - tx0 * 256)))
        cy0 = max(0, int(round(py0 - ty0 * 256)))
        cx1 = min(cols * 256, int(round(px1 - tx0 * 256)))
        cy1 = min(rows * 256, int(round(py1 - ty0 * 256)))
        if cx1 > cx0 and cy1 > cy0:
            canvas = canvas.crop((cx0, cy0, cx1, cy1))
        if max(canvas.size) > 2048:
            canvas.thumbnail((2048, 2048), Image.LANCZOS)
        canvas.save(out_path, format="JPEG", quality=94)
        return True

    def open_3d_viewer(self):
        if self.dem_2d is None or self.hand_2d is None:
            QMessageBox.information(self, "3D Visualization", "Please analyze a DEM first.")
            return

        from scipy.ndimage import zoom as nd_zoom
        h0, w0 = self.dem_2d.shape
        scale = min(1.0, 260.0 / float(max(h0, w0)))
        dem_s = nd_zoom(self.dem_2d, scale, order=1).astype(np.float64) if scale < 1.0 else self.dem_2d.astype(np.float64)
        hand_s = nd_zoom(self.hand_2d, scale, order=1).astype(np.float32) if scale < 1.0 else self.hand_2d.astype(np.float32)
        h, w = dem_s.shape

        # 2-pass Laplacian smoothing for smooth 3D mesh
        for _ in range(2):
            acc_z = dem_s * 4.0
            acc_z[1:, :] += dem_s[:-1, :]; acc_z[0, :] += dem_s[0, :]
            acc_z[:-1, :] += dem_s[1:, :]; acc_z[-1, :] += dem_s[-1, :]
            acc_z[:, 1:] += dem_s[:, :-1]; acc_z[:, 0] += dem_s[:, 0]
            acc_z[:, :-1] += dem_s[:, 1:]; acc_z[:, -1] += dem_s[:, -1]
            dem_s = acc_z / 8.0

        minx, miny, maxx, maxy = self.bounds
        srs = osr.SpatialReference(wkt=self.crs_wkt)
        if srs.IsGeographic():
            lat_c = (miny + maxy) / 2.0
            cw = abs(maxx - minx) / float(w) * 111320.0 * math.cos(math.radians(lat_c))
            ch = abs(maxy - miny) / float(h) * 110540.0
        else:
            lin = srs.GetLinearUnits() or 1.0
            cw = abs(maxx - minx) / float(w) * lin
            ch = abs(maxy - miny) / float(h) * lin
        cell_m = round((cw + ch) / 2.0, 2)

        sat_path = os.path.join(self.tmp_dir, "sat_texture.jpg")
        has_sat = self._fetch_sat_texture(sat_path)

        scene_path = os.path.join(self.tmp_dir, "scene_data.json")
        with open(scene_path, "w", encoding="utf-8") as f:
            json.dump({
                "title": f"3D Flood View — {self.dem_title}",
                "w": w, "h": h, "cell": cell_m,
                "level": self.current_level,
                "has_sat": has_sat,
                "area_by_m": self.area_by_m,
                "z": [round(float(v), 1) for v in dem_s.ravel()],
                "hand": [round(float(v), 1) for v in hand_s.ravel()],
            }, f)

        self._ensure_server()
        webbrowser.open(f"http://127.0.0.1:{self.server_port}/viewer_3d.html?t={self.current_level}")
