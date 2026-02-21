from solver.tools import filter_tools_for_agent

MOCK_TOOLS = [
    {"name": "geogebra_create_point", "description": "Create a point", "input_schema": {}},
    {"name": "geogebra_export_svg", "description": "Export SVG", "input_schema": {}},
    {"name": "performance_benchmark", "description": "Run benchmark", "input_schema": {}},
    {"name": "echo", "description": "Echo message", "input_schema": {}},
    {"name": "ping", "description": "Ping", "input_schema": {}},
    {"name": "create_document", "description": "Create SVG doc", "input_schema": {}},
    {"name": "add_circle", "description": "Add circle", "input_schema": {}},
    {"name": "get_svg_string", "description": "Get SVG string", "input_schema": {}},
    {"name": "save_file", "description": "Save to disk", "input_schema": {}},
]


def test_filters_out_performance_tools():
    result = filter_tools_for_agent(MOCK_TOOLS)
    names = [t["name"] for t in result]
    assert "performance_benchmark" not in names


def test_filters_out_utility_tools():
    result = filter_tools_for_agent(MOCK_TOOLS)
    names = [t["name"] for t in result]
    assert "echo" not in names
    assert "ping" not in names


def test_keeps_geometry_tools():
    result = filter_tools_for_agent(MOCK_TOOLS)
    names = [t["name"] for t in result]
    assert "geogebra_create_point" in names
    assert "create_document" in names
    assert "add_circle" in names


def test_keeps_svg_export_tools():
    result = filter_tools_for_agent(MOCK_TOOLS)
    names = [t["name"] for t in result]
    assert "get_svg_string" in names


def test_filters_out_save_file():
    result = filter_tools_for_agent(MOCK_TOOLS)
    names = [t["name"] for t in result]
    assert "save_file" not in names
