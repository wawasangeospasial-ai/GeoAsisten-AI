# -*- coding: utf-8 -*-
# GeoAsisten AI by Wasgeo
# Copyright (C) 2026 wasgeo
#
# Program ini adalah perangkat lunak bebas; Anda dapat mendistribusikan dan/atau
# memodifikasinya di bawah ketentuan GNU General Public License versi 2 atau
# (sesuai pilihan Anda) versi yang lebih baru. Lihat berkas LICENSE.
"""Registri tool agent.

``build_agent_tools`` merakit semua tool dari builder per kelompok fungsi dan
mengembalikan kamus yang sama seperti sebelum refactor."""

import inspect
import threading
from typing import Any, Dict, List, Optional

from ..core.confirmation import ConfirmationBridge
from .algorithms import build_algorithm_tools
from .consolidated import build_consolidated_tools
from .context import create_tool_context
from .editing import build_editing_tools
from .inspection import build_inspection_tools
from .layer_control import build_layer_control_tools
from .layer_io import build_layer_io_tools
from .layout import build_layout_tools
from .measurement import build_measurement_tools
from .planning import build_planning_tools
from .project import build_project_tools
from .shared import build_shared_helpers
from .symbology import build_symbology_tools


def build_agent_tools(
    confirm_bridge: Optional[ConfirmationBridge] = None,
    stop_event: Optional[threading.Event] = None,
    artifacts: Optional[Dict[str, Any]] = None,
    step_log: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Membangun kamus tool geospasial terstruktur yang boleh dipanggil agent."""
    ctx = create_tool_context(confirm_bridge, stop_event, artifacts, step_log)
    _check_stop = ctx.check_stop

    # Urutan builder penting: builder belakangan boleh memakai hasil builder sebelumnya.
    shared: Dict[str, Any] = {}
    for builder in (
        build_shared_helpers,
        build_inspection_tools,
        build_algorithm_tools,
        build_layer_io_tools,
        build_symbology_tools,
        build_layout_tools,
        build_planning_tools,
        build_project_tools,
        build_layer_control_tools,
        build_editing_tools,
        build_measurement_tools,
        build_consolidated_tools,
    ):
        shared.update(builder(ctx, shared))

    tools_dict = {
        "artifacts": ctx.artifacts,
        "step_log": ctx.step_log,
        "set_plan": shared["set_plan"],
        "mark_step_done": shared["mark_step_done"],
        "revise_plan": shared["revise_plan"],
        "get_plan": shared["get_plan"],
        "workspace_state": shared["workspace_state"],
        "set_artifact": ctx.set_artifact,
        "get_artifact": ctx.get_artifact,
        "resolve_target_layer": ctx.resolve_target_layer,
        "format_layer_info": shared["format_layer_info"],
        "tool_inspect_layer": shared["tool_inspect_layer"],
        "tool_get_active_layer": shared["tool_get_active_layer"],
        "tool_inspect_algorithm": shared["tool_inspect_algorithm"],
        "tool_list_processing_providers": shared["tool_list_processing_providers"],
        "tool_discover_algorithms": shared["tool_discover_algorithms"],
        "tool_search_algorithms": shared["tool_search_algorithms"],
        "tool_get_algorithm_history": shared["tool_get_algorithm_history"],
        "verify_output_layer": shared["verify_output_layer"],
        "check_layer_ready": shared["check_layer_ready"],
        "confirm_action": ctx.confirm_action,
        "tool_list_layers": shared["tool_list_layers"],
        "tool_find_layer": shared["tool_find_layer"],
        "tool_unique_values": shared["tool_unique_values"],
        "tool_save_vector_layer": shared["tool_save_vector_layer"],
        "tool_save_project": shared["tool_save_project"],
        "tool_run_algorithm": shared["tool_run_algorithm"],
        "tool_find_spatial_files": shared["tool_find_spatial_files"],
        "tool_add_vector_layer": shared["tool_add_vector_layer"],
        "tool_add_raster_layer": shared["tool_add_raster_layer"],
        "tool_remove_layer": shared["tool_remove_layer"],
        "tool_zoom_to_layer": shared["tool_zoom_to_layer"],
        "tool_apply_symbology": shared["tool_apply_symbology"],
        "tool_create_map_layout": shared["tool_create_map_layout"],
        "tool_export_layout": shared["tool_export_layout"],
        "tool_verify_output_layer": shared["verify_output_layer"],
        "tool_read_features": shared["tool_read_features"],
        "tool_set_layer_visibility": shared["tool_set_layer_visibility"],
        "tool_rename_layer": shared["tool_rename_layer"],
        "tool_set_layer_opacity": shared["tool_set_layer_opacity"],
        "tool_move_layer": shared["tool_move_layer"],
        "tool_set_layer_labels": shared["tool_set_layer_labels"],
        "tool_new_project": shared["tool_new_project"],
        "tool_open_project": shared["tool_open_project"],
        "tool_duplicate_layer": shared["tool_duplicate_layer"],
        "tool_edit_mode": shared["tool_edit_mode"],
        "tool_measure_features": shared["tool_measure_features"],
        "tool_measure_distance": shared["tool_measure_distance"],
        "tool_measure_between_points": shared["tool_measure_between_points"],
        "tool_add_layer": shared["tool_add_layer"],
        "tool_manage_project": shared["tool_manage_project"],
        "tool_measure": shared["tool_measure"],
        "tool_manage_layer": shared["tool_manage_layer"],
    }

    def tool_list_available() -> List[str]:
        _check_stop()
        return sorted(name for name, value in tools_dict.items() if callable(value) and not name.startswith("_"))

    def tool_dispatch(name: str, arguments: Optional[Dict[str, Any]] = None) -> Any:
        _check_stop()
        fn = tools_dict.get(str(name))
        if not callable(fn):
            raise KeyError(f"Tool '{name}' tidak ditemukan atau tidak dapat dipanggil.")
        kwargs = dict(arguments or {})
        signature = inspect.signature(fn)
        try:
            signature.bind(**kwargs)
        except TypeError as exc:
            raise TypeError(
                f"Argumen untuk '{name}' tidak sesuai tanda tangan {signature}: {exc}. "
                "Letakkan semua argumen di dalam objek \"arguments\" pada pemanggilan tool, "
                "mis. {\"name\": \"" + str(name) + "\", \"arguments\": {...}}."
            ) from None
        return fn(**kwargs)

    tools_dict["tool_list_available"] = tool_list_available
    tools_dict["tool_dispatch"] = tool_dispatch
    return tools_dict
