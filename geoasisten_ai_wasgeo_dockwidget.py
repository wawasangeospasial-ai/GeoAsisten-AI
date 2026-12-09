# -*- coding: utf-8 -*-
# GeoAsisten AI by Wasgeo
# Copyright (C) 2026 wasgeo
#
# Program ini adalah perangkat lunak bebas; Anda dapat mendistribusikan dan/atau
# memodifikasinya di bawah ketentuan GNU General Public License versi 2 atau
# (sesuai pilihan Anda) versi yang lebih baru. Lihat berkas LICENSE.
"""Modul kompatibilitas.

Kode telah dipecah ke subpaket ``core``, ``ai``, ``tools``, dan ``ui``. Berkas ini
hanya mengekspor ulang nama-nama lama agar skrip eksternal (mis. uji konsol yang
memakai ``from geoasisten_ai_wasgeo.geoasisten_ai_wasgeo_dockwidget import ...``)
tetap berfungsi. Kode baru sebaiknya mengimpor langsung dari subpaket.
"""
# ruff: noqa: F401

from .core.compat import (
    _DIST_DEGREES,
    _DIST_METERS,
    _EXPORT_OK,
    _GEOM_LINE,
    _GEOM_NULL,
    _GEOM_POINT,
    _GEOM_POLYGON,
    _LAYER_RASTER,
    _LAYER_VECTOR,
    _LAYOUT_MM,
    _LazyProcessing,
    _PARAM_FLAG_OPTIONAL,
    _RAMP_INTERPOLATED,
    _STAT_MAX,
    _STAT_MIN,
    _WRITER_OK,
    _WRITER_OVERWRITE_FILE,
    _enum_first,
    _make_font,
    _resolve_qgis_enum,
    processing,
)
from .core.constants import (
    DEFAULT_FONT_SIZE,
    MAX_AGENT_STEPS,
    MAX_AUTO_FIX,
    MAX_FONT_SIZE,
    MAX_HISTORY_MESSAGES,
    MIN_FONT_SIZE,
    MODEL_CACHE_PREFIX,
    THEME_OPTIONS,
)
from .core.providers import (
    PROVIDER_PRESETS,
    _LOCAL_HOSTS,
    endpoint_host,
    get_provider_preset,
    is_local_endpoint,
    sanitize_provider_base_url,
)
from .core.settings_store import (
    _AUTH_REF_PREFIX,
    _AUTH_SECRET_PREFIX,
    _LEGACY_API_KEY_SETTING,
    _provider_auth_setting_key,
    load_cached_provider_models,
    load_provider_api_key,
    normalize_font_size,
    normalize_theme_mode,
    save_cached_provider_models,
    save_provider_api_key,
)
from .core.state import (
    AgentWorkspaceState,
    UserCancelledError,
)
from .core.text_utils import (
    _format_duration,
    _mask_sensitive_text,
    _sanitize_for_json,
    format_error_with_diagnosis,
)
from .core.http_utils import (
    read_limited_response,
)
from .core.response_parser import (
    _RESPONSE_KEY_ALIASES,
    _RESPONSE_WRAPPER_KEYS,
    _THINK_BLOCK_RE,
    _THINK_UNCLOSED_RE,
    _has_canonical_key,
    _has_known_key,
    _normalize_response_dict,
    _strip_outer_fence,
    _strip_reasoning_text,
    _unwrap_response,
    extract_json_object,
    response_json_is_complete,
)
from .core.processing_utils import (
    _get_param_type_name,
    _is_param_optional,
    _is_param_output_dest,
    _resolve_field_names_from_params,
    inspect_processing_algorithm,
    validate_output_target_path,
    validate_processing_algorithm,
)
from .core.confirmation import (
    ConfirmationBridge,
    require_user_confirmation,
)
from .core.project_context import (
    _format_crs_map_units,
    _get_raster_metadata,
    _get_vector_field_samples,
    _get_vector_field_types,
    _resolve_layer_obj,
    get_qgis_project_context,
)
from .core.actions import (
    MAX_ACTION_ENTRIES_PER_SESSION,
    _ALG_RISK_EXACT,
    _ALG_RISK_EXTRA_KEYWORDS,
    _ALG_RISK_KEYWORDS,
    _KNOWN_PROVIDER_IDS,
    _PARAM_FREE_TEXT_NAMES,
    _TOOL_RISK,
    _URL_PREFIXES,
    _USER_CODE_PROVIDER_IDS,
    _path_within,
    _short_text,
    action_notes,
    action_risk_note,
    build_action_summary,
    build_algorithm_confirmation_message,
    classify_algorithm_risk,
    classify_parameter_risk,
    default_safe_roots,
    format_action_entries,
    summarize_tool_action,
)
from .core.self_test import (
    geoasisten_security_self_test,
)
from .ai.prompts import (
    build_system_prompt,
)
from .ai.provider_api import (
    _fetch_provider_models,
    _probe_target_model,
    probe_provider_connection,
)
from .ai.worker import (
    AIWorker,
    _ANTHROPIC_VARIANTS,
    _COMPAT_VARIANTS,
    _GEMINI_VARIANTS,
    _TRANSIENT_HTTP,
    _VARIANT_CACHE,
    _variant_order,
)
from .ui.theme import (
    build_dock_stylesheet,
    detect_effective_theme,
)
from .ui.widgets import (
    ActionDetailsDialog,
    AutoResizingPromptTextEdit,
)
from .ui.settings_dialog import (
    GeoAsistenSettingsDialog,
    ProviderDiscoveryWorker,
)
from .ui.dockwidget import (
    GeoAsistenDockWidget,
)
from .tools import (
    build_agent_tools,
)
from .tools.context import ToolContext

__all__ = [
    "AIWorker",
    "ActionDetailsDialog",
    "AgentWorkspaceState",
    "AutoResizingPromptTextEdit",
    "ConfirmationBridge",
    "DEFAULT_FONT_SIZE",
    "GeoAsistenDockWidget",
    "GeoAsistenSettingsDialog",
    "MAX_ACTION_ENTRIES_PER_SESSION",
    "MAX_AGENT_STEPS",
    "MAX_AUTO_FIX",
    "MAX_FONT_SIZE",
    "MAX_HISTORY_MESSAGES",
    "MIN_FONT_SIZE",
    "MODEL_CACHE_PREFIX",
    "PROVIDER_PRESETS",
    "ProviderDiscoveryWorker",
    "THEME_OPTIONS",
    "ToolContext",
    "UserCancelledError",
    "_ALG_RISK_EXACT",
    "_ALG_RISK_EXTRA_KEYWORDS",
    "_ALG_RISK_KEYWORDS",
    "_ANTHROPIC_VARIANTS",
    "_AUTH_REF_PREFIX",
    "_AUTH_SECRET_PREFIX",
    "_COMPAT_VARIANTS",
    "_DIST_DEGREES",
    "_DIST_METERS",
    "_EXPORT_OK",
    "_GEMINI_VARIANTS",
    "_GEOM_LINE",
    "_GEOM_NULL",
    "_GEOM_POINT",
    "_GEOM_POLYGON",
    "_KNOWN_PROVIDER_IDS",
    "_LAYER_RASTER",
    "_LAYER_VECTOR",
    "_LAYOUT_MM",
    "_LEGACY_API_KEY_SETTING",
    "_LOCAL_HOSTS",
    "_LazyProcessing",
    "_PARAM_FLAG_OPTIONAL",
    "_PARAM_FREE_TEXT_NAMES",
    "_RAMP_INTERPOLATED",
    "_RESPONSE_KEY_ALIASES",
    "_RESPONSE_WRAPPER_KEYS",
    "_STAT_MAX",
    "_STAT_MIN",
    "_THINK_BLOCK_RE",
    "_THINK_UNCLOSED_RE",
    "_TOOL_RISK",
    "_TRANSIENT_HTTP",
    "_URL_PREFIXES",
    "_USER_CODE_PROVIDER_IDS",
    "_VARIANT_CACHE",
    "_WRITER_OK",
    "_WRITER_OVERWRITE_FILE",
    "_enum_first",
    "_fetch_provider_models",
    "_format_crs_map_units",
    "_format_duration",
    "_get_param_type_name",
    "_get_raster_metadata",
    "_get_vector_field_samples",
    "_get_vector_field_types",
    "_has_canonical_key",
    "_has_known_key",
    "_is_param_optional",
    "_is_param_output_dest",
    "_make_font",
    "_mask_sensitive_text",
    "_normalize_response_dict",
    "_path_within",
    "_probe_target_model",
    "_provider_auth_setting_key",
    "_resolve_field_names_from_params",
    "_resolve_layer_obj",
    "_resolve_qgis_enum",
    "_sanitize_for_json",
    "_short_text",
    "_strip_outer_fence",
    "_strip_reasoning_text",
    "_unwrap_response",
    "_variant_order",
    "action_notes",
    "action_risk_note",
    "build_action_summary",
    "build_agent_tools",
    "build_algorithm_confirmation_message",
    "build_dock_stylesheet",
    "build_system_prompt",
    "classify_algorithm_risk",
    "classify_parameter_risk",
    "default_safe_roots",
    "detect_effective_theme",
    "endpoint_host",
    "extract_json_object",
    "format_action_entries",
    "format_error_with_diagnosis",
    "geoasisten_security_self_test",
    "get_provider_preset",
    "get_qgis_project_context",
    "inspect_processing_algorithm",
    "is_local_endpoint",
    "load_cached_provider_models",
    "load_provider_api_key",
    "normalize_font_size",
    "normalize_theme_mode",
    "probe_provider_connection",
    "processing",
    "read_limited_response",
    "require_user_confirmation",
    "response_json_is_complete",
    "sanitize_provider_base_url",
    "save_cached_provider_models",
    "save_provider_api_key",
    "summarize_tool_action",
    "validate_output_target_path",
    "validate_processing_algorithm",
]
