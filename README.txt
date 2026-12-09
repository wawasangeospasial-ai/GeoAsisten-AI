GEOASISTEN AI BY WASGEO 1.0.0
=====================================

AI-powered assistant for geospatial analysis, data processing, and mapping in QGIS.

DOCUMENTATION
-------------
- README.md: overview, installation, and initial usage.
- docs/PANDUAN_API_KEY.md: provider configuration, API keys, and connection tests.
- docs/FITUR_DAN_CATATAN_RILIS.md: feature list and release notes.
- docs/KOMPATIBILITAS_QGIS.md: QGIS compatibility and known limitations.
- docs/STRUKTUR_KODE.md: source code structure and tool development notes.

INSTALLATION
------------
1. Open QGIS.
2. Select Plugins > Manage and Install Plugins.
3. Open the Install from ZIP tab.
4. Select the GeoAsisten AI plugin ZIP package.
5. Click Install Plugin.
6. Enable GeoAsisten AI in the plugin list if it is not already enabled.

CREDENTIAL SECURITY
-------------------
AI provider API keys are stored through QGIS Authentication Manager.
Configure the QGIS Master Password and never share your API key or
Master Password with anyone.

EXECUTION MODE
--------------
Tool-Only Execution is the only execution mode. QGIS actions are
performed through structured tool calls; the plugin does not directly
execute AI-generated Python code (the legacy exec() path has been removed).

IMPORTANT LIMITATIONS
---------------------
- Algorithms that execute code, download/upload data, run SQL or access
  databases, use user-created scripts/models/projects, or come from
  third-party providers require user confirmation first.
- PRIVACY: when using an internet-based AI provider, messages, layer and
  field names, sample attribute values, and tool results are sent to the
  provider. The plugin does not display a separate consent dialog. Local
  models do not send data outside your computer through the local connection.
- Project data (layer names, field names, and attributes) is read by the
  AI and may contain hidden instructions. Do not open untrusted data
  while the assistant is active. Work with copies of your data.

ACTION DETAILS
--------------
The "Action Details (n)" button beside the status opens a list of tools
run by the AI in the active session, including step summaries, arguments,
and results. The counter increases whenever a tool is run. Actions
involving code, network access, databases, or files are marked with an
informational warning. The same details are written to the QGIS Message
Log ("GeoAsisten AI" tab). Use Stop to interrupt an action sequence.

RELEASE NOTES
-------------
Plugin metadata version: 1.0.0.
This software is based on developer-reported internal tests; mainly tested on QGIS 3.34 (Windows).
The primary live test environment is QGIS 3.34 on Windows. QGIS 4.4.0
has received partial manual testing; full QGIS 4 compatibility has not been
established. The metadata declares qgisMinimumVersion=3.34 and
qgisMaximumVersion=4.99. This maximum is not a claim of full QGIS 4 support.
See docs/KOMPATIBILITAS_QGIS.md for details.

License: GNU General Public License version 2 or later. See LICENSE.
