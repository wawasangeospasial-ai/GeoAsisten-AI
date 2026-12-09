# -*- coding: utf-8 -*-
# GeoAsisten AI by Wasgeo
# Copyright (C) 2026 wasgeo
#
# Program ini adalah perangkat lunak bebas; Anda dapat mendistribusikan dan/atau
# memodifikasinya di bawah ketentuan GNU General Public License versi 2 atau
# (sesuai pilihan Anda) versi yang lebih baru. Lihat berkas LICENSE.
"""Tool perencanaan agent (rencana langkah) dan status ruang kerja."""

from typing import Any, Dict, List

from ..core.state import AgentWorkspaceState
from .context import ToolContext


def build_planning_tools(ctx: ToolContext, shared: Dict[str, Any]) -> Dict[str, Any]:
    """Tool perencanaan agent (rencana langkah) dan status ruang kerja."""
    _check_stop = ctx.check_stop
    _log_step = ctx.log_step
    artifacts = ctx.artifacts

    def set_plan(steps: List[str]) -> List[Dict[str, Any]]:
        _check_stop()
        plan_items = [
            {"step_no": i + 1, "task": str(v).strip(), "status": "pending", "note": ""}
            for i, v in enumerate(steps or [])
            if str(v).strip()
        ]
        artifacts["_agent_plan"] = plan_items
        _log_step(f"Rencana agent disusun ({len(plan_items)} tahap).")
        return plan_items

    def mark_step_done(step_number: int, note: str = "") -> List[Dict[str, Any]]:
        _check_stop()
        plan_items = list(artifacts.get("_agent_plan") or [])
        idx = int(step_number) - 1
        if 0 <= idx < len(plan_items):
            plan_items[idx]["status"] = "done"
            plan_items[idx]["note"] = str(note or "").strip()
            artifacts["_agent_plan"] = plan_items
            _log_step(f"Rencana tahap #{step_number} selesai.")
        return plan_items

    def revise_plan(new_steps: List[str], reason: str = "") -> List[Dict[str, Any]]:
        _check_stop()
        plan = [
            {"step_no": i + 1, "task": str(v).strip(), "status": "pending", "note": ""}
            for i, v in enumerate(new_steps or [])
            if str(v).strip()
        ]
        artifacts["_agent_plan"] = plan
        _log_step("Rencana agent direvisi" + (f": {reason}" if reason else "."))
        return plan

    def get_plan() -> List[Dict[str, Any]]:
        _check_stop()
        return list(artifacts.get("_agent_plan") or [])

    workspace_state = artifacts.get("_agent_workspace_state")
    if not isinstance(workspace_state, AgentWorkspaceState):
        workspace_state = AgentWorkspaceState()
        artifacts["_agent_workspace_state"] = workspace_state
    workspace_state.processing_history = list(artifacts.get("_processing_algorithm_history", [])[-20:])

    return {
        "set_plan": set_plan,
        "mark_step_done": mark_step_done,
        "revise_plan": revise_plan,
        "get_plan": get_plan,
        "workspace_state": workspace_state,
    }
