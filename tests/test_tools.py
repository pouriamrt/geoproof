from unittest.mock import MagicMock
from solver.tools import exclude_tool_filter, solver_tool_filter, EXCLUDED_TOOLS


def _make_mock_tool(name):
    """Create a mock tool object with a .name attribute."""
    tool = MagicMock()
    tool.name = name
    return tool


def test_filters_out_performance_tools():
    tool = _make_mock_tool("performance_benchmark")
    assert exclude_tool_filter(tool) is False


def test_filters_out_utility_tools():
    assert exclude_tool_filter(_make_mock_tool("echo")) is False
    assert exclude_tool_filter(_make_mock_tool("ping")) is False


def test_keeps_geometry_tools():
    assert exclude_tool_filter(_make_mock_tool("geogebra_create_point")) is True
    assert exclude_tool_filter(_make_mock_tool("create_document")) is True
    assert exclude_tool_filter(_make_mock_tool("add_circle")) is True


def test_keeps_svg_export_tools():
    assert exclude_tool_filter(_make_mock_tool("get_svg_string")) is True


def test_filters_out_save_file():
    assert exclude_tool_filter(_make_mock_tool("save_file")) is False


def test_excluded_tools_count():
    assert len(EXCLUDED_TOOLS) > 20


# --- solver_tool_filter tests ---


def test_solver_keeps_geogebra_tools():
    assert solver_tool_filter(_make_mock_tool("geogebra_create_point")) is True
    assert solver_tool_filter(_make_mock_tool("geogebra_solve_equation")) is True


def test_solver_keeps_non_excluded_tools():
    """Solver filter now keeps all non-excluded tools (no SVG tools to block)."""
    assert solver_tool_filter(_make_mock_tool("create_document")) is True
    assert solver_tool_filter(_make_mock_tool("add_line")) is True
