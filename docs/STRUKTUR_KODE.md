# Code Structure

In this refactor, `geoasisten_ai_wasgeo_dockwidget.py` (7,743 lines in the pre-refactor file) was split into subpackages. The refactor was intended to preserve behavior while moving functions and tools into their respective modules.

```text
geoasisten_ai_wasgeo/
├── __init__.py                       classFactory
├── geoasisten_ai_wasgeo.py           plugin class (menu, toolbar, dock lifecycle)
├── geoasisten_ai_wasgeo_dockwidget.py  shim: re-exports legacy names (test-script compatibility)
├── core/      core logic without UI
│   ├── compat.py            Qt5/Qt6 and QGIS 3/4 compatibility, enums, lazy Processing import
│   ├── constants.py         agent limits, font sizes, theme options
│   ├── providers.py         provider presets, URL sanitization, local endpoint detection
│   ├── settings_store.py    API key storage (QgsAuthManager), model cache
│   ├── state.py             UserCancelledError, AgentWorkspaceState
│   ├── text_utils.py        duration/error formatting, secret masking, JSON serialization
│   ├── http_utils.py        bounded HTTP response reading
│   ├── safe_utils.py        http/https-only urlopen wrapper and logged exception handling
│   ├── response_parser.py   extraction and normalization of JSON from model responses
│   ├── processing_utils.py  Processing algorithm inspection and validation
│   ├── confirmation.py      ConfirmationBridge, require_user_confirmation
│   ├── project_context.py   layer metadata and project context
│   ├── actions.py           Action Details and algorithm/parameter risk classification
│   └── self_test.py         geoasisten_security_self_test()
├── ai/        communication with AI providers
│   ├── prompts.py, provider_api.py, worker.py
├── tools/     agent tools grouped by function
│   ├── __init__.py          build_agent_tools() (assembles all builders)
│   ├── context.py           ToolContext: artifacts, logging, stopping, confirmation
│   ├── shared.py            helpers shared by tools
│   ├── inspection.py        layer inspection, unique values, attribute reading
│   ├── algorithms.py        algorithm discovery/inspection/execution, output verification
│   ├── layer_io.py          add/remove/save/duplicate layers
│   ├── symbology.py, layout.py, planning.py, project.py
│   ├── layer_control.py, editing.py, measurement.py
│   └── consolidated.py      consolidated tools (add_layer, manage_project, measure, manage_layer)
└── ui/        dock panel, settings dialog, theme
```

## Adding a new tool

1. Implement the `tool_xxx` function in the appropriate builder (or create a new `tools/*.py` module).
2. If you create a new module, register its builder in `tools/__init__.py`. Builder order matters: a later builder can use results from an earlier builder through `shared[...]`.
3. Add an entry such as `"tool_xxx": shared["tool_xxx"]` to `tools_dict`, then update the system prompt in `ai/prompts.py` if needed.

## Notes

- `_enum_first` now reads the `qgis.core` namespace explicitly (previously it used the dockwidget module's `globals()`, which could not simply be moved).
- Identical duplicate definitions of `_THINK_BLOCK_RE` were removed.
- External scripts that monkeypatch attributes on the legacy dockwidget module may need to target the new module where the relevant name now lives.
