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


def filter_tools_for_agent(tools: list[dict]) -> list[dict]:
    """Filter tool list to only include tools useful for geometry solving."""
    return [t for t in tools if t["name"] not in EXCLUDED_TOOLS]
