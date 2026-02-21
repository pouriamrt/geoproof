import pytest
from solver.mcp_client import MCPClientManager


def test_manager_initializes_with_no_sessions():
    manager = MCPClientManager()
    assert manager.geogebra_session is None
    assert manager.svgwriter_session is None


def test_manager_has_connect_and_cleanup():
    manager = MCPClientManager()
    assert callable(getattr(manager, "connect", None))
    assert callable(getattr(manager, "cleanup", None))


def test_manager_has_call_tool():
    manager = MCPClientManager()
    assert callable(getattr(manager, "call_tool", None))


def test_manager_has_get_cached_tools():
    manager = MCPClientManager()
    assert callable(getattr(manager, "get_cached_tools", None))
    assert manager.get_cached_tools() == []
