# Features and Release Notes

## Package information

- Name: GeoAsisten AI by Wasgeo
- Plugin metadata version: 1.0.0
- Distribution status: public release (`experimental=False`); mainly tested on QGIS 3.34 on Windows
- Metadata author: wasgeo
- `qgisMinimumVersion`: 3.34
- `qgisMaximumVersion`: 4.99 (QGIS 4.4.0 has partial manual test coverage only; the metadata maximum does not claim full QGIS 4 compatibility. See `KOMPATIBILITAS_QGIS.md`.)

## Features tested during developer testing

Based on test results reported during development and live testing of the refactored 0.3 package:

- Clip and Buffer operations.
- Slope operation and adding the resulting raster to the project.
- Layer inspection and checks for layer existence/validity.
- Handling of missing layers.
- Dynamic Processing algorithm discovery from the QGIS registry.
- Discovery of algorithms related to Buffer and Slope.
- Raster interpolation discovery focused on `qgis:idwinterpolation` and `qgis:tininterpolation`.
- Processing algorithm metadata inspection, including name, ID, description, type, required status, default value, enum options, and output indicators.
- Tool-Only Execution as the only execution mode.
- API key management through QGIS Authentication Manager.
- Installation and configuration in a new QGIS profile, as reported by the developer.
- Non-Processing tools: adding a raster, renaming a layer, changing visibility and opacity, reading feature attributes, finding layers, retrieving the active layer, duplicating a layer, zooming to a layer, and retrieving unique values.
- Multi-step Processing workflow: Buffer 100 m on `jalan_uji` (3 features), Clip using `administrasi` (3 features), then Dissolve (1 feature). All outputs used EPSG:32750 and were loaded into the project.
- Excel-to-vector attribute join using `KODE_WIL`: 5 output features, 5 matched records, and 0 unjoinable records. The output layer used EPSG:32750.
- Map layout exports for A4 portrait, A4 landscape, A3 portrait, and A3 landscape. The developer/user reported that all four layouts completed correctly in the QGIS 3.34 test environment.
- Security self-test on the refactored 0.3 package: 8 passed, 0 failed, 0 warnings on QGIS 3.34.11; the same 8/8 result was also reported in a QGIS 4.4.0 session.
- Static package audit: all 40 Python files passed syntax parsing; no direct `exec()` or `eval()` calls were found in the plugin source.

## Important notes about test evidence

The parameter-validation scenarios involving `SEGMENTS="abc"`, `PARAMETER_TIDAK_VALID`, and `END_CAP_STYLE=99` were reported as rejected by the AI, and the provided log excerpts did not show a `tool_run_algorithm` call for those cases. However, complete dedicated logs were not available to prove every stage of the execution-prevention path. These results should therefore be described as AI behavior tests, not as a comprehensive execution-path audit.

The A4/A3 layout results above are developer/user-reported live test results. They do not establish layout compatibility on QGIS 4, macOS, or Linux.

## Changes included in the package

- Clarified instructions requiring the AI to present all parameter metadata returned by `tool_inspect_algorithm`.
- Clarified that the AI must not remove, ignore, or automatically correct invalid parameters.
- Fail-closed validation when parameter arguments are not dictionaries or parameter-definition metadata cannot be read.
- Updated raster interpolation discovery so raster queries are normalized and results focus on IDW and TIN.
- Removed the legacy `exec()` execution path; the plugin does not directly execute AI-generated Python code. Note: some Processing algorithms (for example, `qgis:advancedpythonfieldcalculator`) accept code as an algorithm parameter; see the Security section in `README.md`.
- AI action details can now be viewed through the **Action Details** button in the chat panel, including summaries, arguments, and results. Previously, details were available only in the QGIS Message Log.
- Google Gemini API keys are sent through the `x-goog-api-key` header, not URL parameters.
- Removed dead code left over from the legacy code-execution mode (AST validator, restricted builtins, old prompts, and the `kode` response key).
- Added initial Qt6/QGIS 4 compatibility changes (scoped enums, no top-level `QVariant` import, and `QAction` imported from `QtGui`). QGIS 4 compatibility remains partial; see `KOMPATIBILITAS_QGIS.md`.
- Raised the minimum QGIS version to 3.34; added the LICENSE file (GPL v2 or later); completed metadata; kept `experimental=True` until 0.3.2.

## Known limitations

- The main live test environment is QGIS 3.34.11 on Windows; compatibility with all earlier or later releases has not been established.
- QGIS 4 / Qt6 was partially tested on QGIS 4.4.0. The latest security self-test passed 8/8, including risk classification and fail-closed confirmation checks. `tool_save_project`, portrait layouts, and paper sizes other than A4 have not been verified end-to-end on QGIS 4.4.0. See `KOMPATIBILITAS_QGIS.md`.
- Available Processing algorithms depend on the providers installed and enabled in the QGIS installation.
- AI model availability, endpoints, quotas, and provider behavior may change.
- A correct AI response is not always independent proof that an algorithm was never called; inspect the execution log when auditing tool behavior.
- The plugin does not provide a direct tool to edit attribute values or add/delete features. Edit mode controls the editing session; actual editing is still performed through QGIS or Processing algorithms.

## Release notes 0.1

This package combined the plugin version used as the basis for developer testing, improvements to Processing algorithm inspection metadata, and stricter parameter validation. It did not claim that every QGIS/provider/model combination had been tested.

Before public distribution, test the QGIS versions you intend to support and review all compatibility claims.

- Layout export asks for user confirmation if the target file (PDF/PNG/JPG/TIFF) already exists. Existing files are not overwritten without approval; new files are exported without an overwrite prompt.
- The map layout was improved with a page frame, a main map frame that fills the page, and a map information box (legend, north arrow, scale bar, coordinate reference system, date, and optional data source). The information box is placed on the right for A4 landscape and below the map for A4 portrait. At that release stage, only A4 was supported.

## Release notes 0.2

- Added user confirmation for potentially risky Processing algorithms: code execution (for example, `qgis:advancedpythonfieldcalculator`), downloads/uploads, SQL/database access, user-created scripts/models/projects, and third-party providers. The dialog shows the algorithm, reason, and parameters. Without approval, the algorithm is not run (fail-closed if the confirmation path is unavailable). No algorithms are blocked outright. **This had not been tested in the QGIS application when the 0.2 notes were written.**
- Added a security self-test (P7) for algorithm risk classification and local endpoint detection.
- Added `tool_save_project` to save a project as `.qgz`/`.qgs` (similar to Save As). It asks before overwriting an existing target, verifies the written file, and warns about temporary (memory) layers or layers stored in the Temp folder. **This had not been tested in the QGIS application when the 0.2 notes were written.**
- Correction: “Save Project” was removed from the 0.1 tested-feature list because the 0.1 code did not contain a dedicated tool for it.
- Improved `tool_discover_algorithms` to match terms in any order and search algorithm tags; if no match is found, it also searches help text. The system prompt instructs the model to translate Indonesian terms into English keywords and try synonyms before reporting that an algorithm was not found. **This had not been tested in the QGIS application when the 0.2 notes were written.**
- Improved connection-status detection so words such as “connected” in a data request (for example, “select roads connected to the river”) are not mistaken for a model connection test. A connection test is triggered by short messages mentioning model/AI/API or very short status phrases such as “check connection”. **This had not been tested in the QGIS application when the 0.2 notes were written.**
- Risky-algorithm confirmation also checks selected AI-supplied parameter values (free-text EXTRA/CODE/FORMULA/SQL/PIPELINE/COMMAND/SCRIPT, network URLs, and file paths outside project/home/temp folders), not only the algorithm name. **This had not been tested in the QGIS application when the 0.2 notes were written.**
- Empty algorithm searches now return `no_match` guidance: per-word typo corrections, similar algorithms, and group names, helping local models avoid guessing. **This had not been tested in the QGIS application when the 0.2 notes were written.**
- Processing module import is deferred (lazy) so the plugin does not fail to load if the Processing plugin is not ready yet.
- Panel lifecycle handling was improved: the panel is parented to the QGIS main window, can be reopened if only hidden, and is cleaned up when the plugin is unloaded.
- The icon was resized to 128 × 128 pixels.
- Partial manual testing was reported on QGIS 4.4.0 (Windows 11); see `KOMPATIBILITAS_QGIS.md`.

## Release notes 1.0.0

- First stable release. The plugin is no longer flagged as experimental (`experimental=False` in `metadata.txt`) so it appears in the Plugin Manager without enabling experimental plugins. Code is identical to 0.3.2.

## Release notes 0.3.2

- **Security scan fixes (no feature changes):** all HTTP requests now go through `safe_urlopen()`, which only allows `http`/`https` URLs. Silent `except Exception: pass/continue` blocks now log to the QGIS message log via `swallow()`. The self-test no longer contains a literal secret-like string (a random value is generated at runtime). Flake8 style issues (E731, E741) were fixed.
- Versions 0.3.1 and 0.3.2 contain the same changes; 0.3.2 only corrects a remaining secret-detection false positive in `core/self_test.py`.
- The test results listed under Release notes 0.3 were reported on version 0.3 and have not been repeated for 0.3.2 or 1.0.0.

## Release notes 0.3

The 0.3 refactored package has been tested in the QGIS 3.34.11 live environment. The following results were reported:

- **Fix:** prompt rule 6 referred to `verify_output_layer`, although only names prefixed with `tool_` were allowed. It is now registered as `tool_verify_output_layer`, and the prompt uses that name.
- **Result reporting:** algorithm results now include `selected_count` (the number of selected features). Previously, `feature_count` for *Select by location* represented the total layer feature count.
- **Prompt behavior:** the restriction against following user requests was removed. The model follows the user's chat request; risky operations still require confirmation through a fail-closed dialog. Only user messages in chat are treated as instructions; text inside data (attribute values, layer names, and tool results) is not treated as an instruction (prompt-injection test B8.6). Guidance for Advanced Python Field Calculator syntax (rule 5b; `<field>` syntax has not been verified in QGIS) and a two-consecutive-attempt limit were added.
- **Retry after rejection:** an error message after a user selects Reject no longer blocks an explicit new user request; the model is only prevented from retrying on its own initiative.
- **14 tools added:** `tool_read_features` (read attribute rows, up to 100 per call), `tool_set_layer_visibility`, `tool_rename_layer`, `tool_set_layer_opacity`, `tool_move_layer`, `tool_set_layer_labels`, `tool_duplicate_layer` (copy to a memory layer), `tool_edit_mode` (start, save, rollback, undo, redo, status; *save* and *rollback* require confirmation), `tool_new_project` and `tool_open_project` (ask for confirmation when there are unsaved changes or temporary layers), `tool_measure_features` (area, perimeter, length), `tool_measure_distance` (center-to-center and nearest distance between two features), `tool_measure_between_points`, and `tool_verify_output_layer` (the fix described above).
- **Measurement:** calculations use the project ellipsoid (WGS 84 if the project has no ellipsoid). Results may therefore differ slightly from planar measurements in a projected CRS (for example, an 8,000 m line in UTM may measure approximately 8,003 m).
- **Not provided:** there is no direct tool for changing attribute values or adding/deleting features. Edit mode controls the editing session; editing itself is performed through QGIS or Processing algorithms.
