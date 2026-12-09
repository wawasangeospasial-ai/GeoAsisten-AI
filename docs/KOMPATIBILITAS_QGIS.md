# QGIS Compatibility and Known Limitations

## Metadata declaration

The package `metadata.txt` declares:

- `qgisMinimumVersion=3.34`
- `qgisMaximumVersion=4.99`
- `version=1.0.0`

QGIS 3.34 is the minimum declared version and matches the primary developer test environment. The code uses APIs available in QGIS 3.30 and later (`Qgis.LayerType`, `Qgis.GeometryType`, `Qgis.DistanceUnit`, and `writeAsVectorFormatV3`) and Python 3.9 or later (`str.removeprefix`). Versions older than QGIS 3.34 are not declared as supported. Versions between 3.30 and 3.34 may work but have not been tested.

The maximum is set to **4.99** to allow installation on QGIS releases up to that metadata version. QGIS 4.4.0 has received partial manual testing, but the full QGIS 4 compatibility matrix has not been completed. Therefore, the metadata maximum must not be interpreted as a claim of full QGIS 4 compatibility or as evidence that every QGIS 4 release is supported. Review the tested features and limitations below before deployment.

## QGIS 4 / Qt6 status

**Status: partially tested on QGIS 4.4.0** (Qt 6.11.3, Python 3.12.16, Windows 11), based on previously reported developer manual tests:

- The plugin loaded and was enabled without a traceback; the panel and AI provider connection worked.
- `geoasisten_security_self_test()`: 8 passed, 0 failed, 0 warnings in the latest reported QGIS 4.4.0 test.
- Layer inspection, algorithm discovery, Buffer (`native:buffer`), Slope (`gdal:slope`), and adding a raster to the project.
- A4 landscape map layout and PDF/PNG export (the rendered output was checked and was not blank).
- Categorized and graduated symbology, and raster pseudocolor symbology.
- Saving a vector layer to GeoPackage and reopening it successfully.

**Not verified on QGIS 4:** `tool_save_project`, portrait layouts and paper sizes other than A4, symbology on large datasets, and macOS/Linux. Risk-classification and confirmation fail-closed logic are covered by the latest security self-test, but this does not replace a full end-to-end GUI workflow test. Known cartographic observations from the earlier QGIS 4 test: analysis rasters may be added above vector layers and obscure them in a layout; landscape maps may have unused space at the top or bottom.

The following compatibility changes were made to support a shared codebase for PyQt5 (QGIS 3.34) and PyQt6 (QGIS 4):

- Qt enums use scoped names such as `Qt.AlignmentFlag.AlignHCenter`, `Qt.DockWidgetArea.RightDockWidgetArea`, `QMessageBox.StandardButton.Yes`, and `QPalette.ColorRole.Window`. Unscoped legacy forms are not accepted by PyQt6.
- `QVariant` is no longer imported at module top level because PyQt6 does not provide it there. Its remaining use for JSON value conversion is guarded by `try/except`; `NULL` is imported from `qgis.core`.
- `QAction` is imported from `QtGui` first, with a fallback to `QtWidgets` for Qt5.
- `QFont` is created through a helper (`setBold`) because the constructor using the enum weight was rejected by PyQt6.
- QGIS enums use the newer names (`Qgis.LayerType`, `Qgis.GeometryType`, `Qgis.DistanceUnit`, and `Qgis.MessageLevel`). Names that differ between QGIS 3.x and 4 are resolved through `_enum_first()`.
- Optional Processing parameter flags no longer use the numeric fallback `1` (the actual value is `1 << 3`), which could be incorrect on QGIS versions that no longer provide the old name.

The following behavior still requires live QGIS 4 testing: `QgsLegendStyle`, `QgsLayoutItemShape`, layout export, vector writing, `QgsColorRampShader`, and dock/dialog rendering. Qt6 behavior beyond enum names (for example, stricter type handling) can only be verified by running the plugin.

### QGIS 4 test checklist

The following checks are still required before claiming full QGIS 4 compatibility:

1. Load the plugin in QGIS 4 using a new profile; confirm there is no import traceback (check Message Log / Python Errors).
2. Run the official static compatibility checks, such as the `qgis/pyqgis4-checker` Docker image or the `pyqt5_to_pyqt6.py` script from the QGIS repository, and review any findings.
3. Open the panel and Settings dialog, save an API key, and run Test Connection.
4. Run the full compatibility matrix below, including layout creation, PDF/PNG export, symbology (single, categorized, graduated, raster pseudocolor), and vector saving.
5. Run `geoasisten_security_self_test()` and confirm all tests pass.
6. Record the tested QGIS 4 versions and any limitations. Keep the compatibility statement limited to the versions and features actually tested; the metadata maximum of `4.99` alone does not establish full compatibility.

## Known test environments

The primary live test environment for the current 1.0.0 release (security self-test results were reported on 0.3; 0.3.1–1.0.0 only changed code hygiene and metadata, see release notes) is QGIS 3.34.11 on Windows. The developer also reported installation/configuration on a new QGIS profile. QGIS 4.4.0 has partial test coverage. The latest reported security self-test on QGIS 4.4.0 passed 8 tests with 0 failures and 0 warnings; this does not establish full functional compatibility.

The following additional QGIS 3.34.11 live tests were reported for the 0.3 refactored package:

- Security self-test: 8 passed, 0 failed, 0 warnings.
- Non-Processing tool checks, including adding a raster, layer management (rename, visibility, opacity), feature reading, layer lookup, duplication, and unique-value retrieval.
- Multi-step Processing workflow: Buffer (3 features) → Clip (3 features) → Dissolve (1 feature), with output CRS EPSG:32750.
- Attribute join between a polygon layer and an Excel table using `KODE_WIL`: 5 matched records, 0 unjoinable records, 5 output features, EPSG:32750.
- Layout exports: A4 portrait, A4 landscape, A3 portrait, and A3 landscape. The developer/user reported that all four outputs completed correctly. These layout tests were performed on the QGIS 3.34 test environment and do not establish QGIS 4 layout compatibility.

A separate static package audit reported that all 40 Python files passed syntax parsing and no direct `exec()` or `eval()` calls were found in the plugin source. Static checks do not replace live runtime or security testing.

This is not a full compatibility matrix across QGIS versions or operating systems.

## Usage recommendations

- For initial trials, use the same QGIS version or a version close to the developer test environment.
- Make copies of projects and data before using the plugin on important work.
- Test in a separate QGIS profile first.
- Make sure the required Processing providers are installed and enabled.
- Make sure QGIS Authentication Manager and the Master Password are available when using cloud API keys.
- Keep Tool-Only Execution enabled.

## Claims that are not currently supported

Based on the available evidence, this package must not claim:

- Tested compatibility with every QGIS 3.x release.
- Full compatibility with all QGIS 4 / Qt6 features (only the items listed under QGIS 4 / Qt6 status have partial test evidence).
- Compatibility with QGIS versions earlier than 3.34.
- Full cross-platform compatibility across Windows, macOS, and Linux.
- Availability of every Processing algorithm on every QGIS installation.
- Permanent support for all AI models and provider endpoints.

## Compatibility test matrix for future releases

For every QGIS version intended to be supported, test at least:

1. Plugin installation and activation.
2. Opening the panel and Settings dialog.
3. API key storage and provider connection test.
4. Reading the layer list and inspecting layers.
5. Processing algorithm discovery and inspection.
6. Validation of invalid parameters, unknown parameters, and enum values.
7. Running algorithms on test data.
8. Adding outputs to the project and saving the project.
9. Message Log inspection and error handling.

List only QGIS versions and operating systems that have actually been tested.
