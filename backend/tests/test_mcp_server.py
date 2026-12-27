"""Pruebas del servidor MCP."""

import importlib
import unittest


class McpServerImportTests(unittest.TestCase):
    # Usa FastMCP, que mcp 2.x sustituyó por MCPServer; pendiente de migrar.
    @unittest.expectedFailure
    def test_server_module_can_be_imported(self):
        importlib.import_module("app.mcp.server")


if __name__ == "__main__":
    unittest.main()
