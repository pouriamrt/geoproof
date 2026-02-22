# solver/tools.py

# Tools to exclude from the agent (utility, performance, file I/O)
EXCLUDED_TOOLS = {
    # GeoGebra utility/diagnostic
    "echo", "ping", "server_info",
    "geogebra_instance_status",
    # GeoGebra performance
    "performance_get_stats", "performance_get_pool_stats",
    "performance_warm_up_pool", "performance_clear_metrics",
    "performance_benchmark",
    # GeoGebra animation (not needed for static step-by-step)
    "geogebra_create_slider", "geogebra_animate_parameter",
    "geogebra_trace_object", "geogebra_start_animation",
    "geogebra_stop_animation", "geogebra_animation_status",
    "geogebra_export_animation", "geogebra_animation_demo",
    # GeoGebra educational templates (we handle our own step logic)
    "geogebra_list_educational_templates",
    "geogebra_load_educational_template",
    "geogebra_create_lesson_plan",
    # GeoGebra exports we don't need (we use SVG Writer for rendering)
    "geogebra_export_png", "geogebra_export_svg", "geogebra_export_pdf",
    # SVG Writer file I/O (we get SVG strings, not files)
    "save_file",
    # SVG Writer preview (we handle rendering in the browser)
    "get_svg_preview",
    # SVG Writer patterns (not needed for geometry)
    "add_grid_pattern", "add_checkerboard_pattern",
    "add_dot_grid_pattern", "add_concentric_circles_pattern",
    # SVG Writer gradients (not needed for geometry diagrams)
    "add_linear_gradient", "add_radial_gradient", "list_gradients",
}


# SVG Writer drawing tools (should only be visible to the Renderer subagent)
_SVG_TOOLS = {
    "create_document", "add_line", "add_circle", "add_polygon",
    "add_text", "add_path", "add_rect", "add_ellipse", "add_image",
    "add_group", "get_svg_string", "remove_element", "update_element",
    "list_elements", "list_documents",
}

# GeoGebra tool name prefix (should only be visible to the Solver subagent)
_GEOGEBRA_PREFIX = "geogebra_"


def exclude_tool_filter(tool, readonly_context=None) -> bool:
    """ToolPredicate: returns True for tools that should be kept.

    Legacy filter — blocks EXCLUDED_TOOLS only. Kept for backwards compatibility.
    """
    return tool.name not in EXCLUDED_TOOLS


def solver_tool_filter(tool, readonly_context=None) -> bool:
    """ToolPredicate for the Solver subagent.

    Keeps GeoGebra computation tools; blocks EXCLUDED_TOOLS and SVG drawing tools.
    """
    if tool.name in EXCLUDED_TOOLS:
        return False
    if tool.name in _SVG_TOOLS:
        return False
    return True


def renderer_tool_filter(tool, readonly_context=None) -> bool:
    """ToolPredicate for the Renderer subagent.

    Keeps SVG Writer drawing tools; blocks EXCLUDED_TOOLS and GeoGebra tools.
    """
    if tool.name in EXCLUDED_TOOLS:
        return False
    if tool.name.startswith(_GEOGEBRA_PREFIX):
        return False
    return True
