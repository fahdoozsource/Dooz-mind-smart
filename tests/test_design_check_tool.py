import unittest

from tools.builtin import register_builtin_tools
from tools.registry import ToolContext, ToolRegistry


class TestDesignCheckTool(unittest.TestCase):
    def _registry(self) -> ToolRegistry:
        reg = ToolRegistry()
        register_builtin_tools(reg)
        return reg

    def test_design_check_registered_read_only(self) -> None:
        reg = self._registry()
        tool = reg.get("design_check")
        self.assertIsNotNone(tool)
        assert tool is not None
        self.assertEqual(tool.permission, "read_only")
        self.assertIn("تصميم", tool.description)

    def test_design_check_passes_on_repo(self) -> None:
        reg = self._registry()
        result = reg.execute("design_check", {}, ToolContext())
        self.assertTrue(result.get("ok"), result)
        self.assertEqual(result.get("issues"), [])
        self.assertIn("summary", result)


if __name__ == "__main__":
    unittest.main()
