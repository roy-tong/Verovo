from __future__ import annotations

import unittest

from verovo_healthcheck.mcp_server import TOOLS, handle


class McpParamValidationTest(unittest.TestCase):
    def test_declared_required_tools_return_standard_invalid_params(self):
        required = [t["name"] for t in TOOLS if (t.get("inputSchema") or {}).get("required")]
        self.assertTrue(required)
        for name in required:
            response = handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": {}}})
            self.assertEqual(-32602, response.get("error", {}).get("code"), (name, response))

    def test_unknown_tool_keeps_domain_tool_error_contract(self):
        response = handle({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "not_a_tool", "arguments": {}}})
        self.assertTrue(response["result"]["isError"])


if __name__ == "__main__":
    unittest.main()
