"""The proposed registry block and the OpenFang template match the service and the return path."""

from __future__ import annotations

from pathlib import Path
import re
import sys
import tomllib
import unittest

import yaml

HERE = Path(__file__).resolve().parent
SHUTTLES = HERE.parent
sys.path.insert(0, str(HERE))
from test_mcp_server import load_server  # noqa: E402
from test_rueckweg import load_rueckweg  # noqa: E402

# Changes what a human decided: never without approval, never a tool of the agent.
HUMAN_ONLY = {"design_stufe_freigeben", "design_uebergeben"}


class RegistryBlockTests(unittest.TestCase):
    def setUp(self) -> None:
        self.block = yaml.safe_load((SHUTTLES / "verzeichnis_swedesign.yml").read_text(encoding="utf-8"))["swedesign"]
        self.tools = {tool["name"]: tool for tool in load_server().TOOLS}

    def test_agent_server_and_tool_list_match_the_service(self) -> None:
        self.assertEqual(self.block["agent"], "brain-design")
        self.assertEqual(self.block["mcp_servers"], ["spaces-swedesign"])
        self.assertEqual(self.block["mcp_tools"]["spaces-swedesign"], list(self.tools))

    def test_every_fixed_event_calls_one_known_tool_with_known_parameters(self) -> None:
        fixed = {k: v for k, v in self.block["events"].items() if "tool" in v}
        self.assertEqual({v["tool"] for v in fixed.values()} | {"design_stufe_abgeben"}, set(self.tools))
        for event, spec in fixed.items():
            with self.subTest(event=event):
                self.assertTrue(event.startswith("design."))
                self.assertEqual(spec["execution"], {"kind": "mcp", "server": "spaces-swedesign"})
                schema = self.tools[spec["tool"]]["inputSchema"]
                self.assertLessEqual(set(spec["required_params"]), set(schema["properties"]))
                self.assertLessEqual(set(schema.get("required", [])), set(spec["required_params"]))

    def test_release_handover_start_and_cancel_need_human_provenance(self) -> None:
        for spec in self.block["events"].values():
            if spec.get("tool") in HUMAN_ONLY | {"design_start", "design_abbrechen"}:
                self.assertEqual(spec["required_provenance"], ["approval_ref", "cost_ref"], spec)

    def test_the_model_event_goes_the_return_path_and_no_event_lets_the_model_submit(self) -> None:
        rueckweg = load_rueckweg()
        model = {k: v for k, v in self.block["events"].items() if "rueckweg" in v}
        self.assertEqual(model, {rueckweg.MODELL_EREIGNIS: {"rueckweg": "stufe", "required_params": ["run_id"]}})
        self.assertNotIn("design_stufe_abgeben", {v.get("tool") for v in self.block["events"].values()})


class OpenFangTemplateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.text = (SHUTTLES / "openfang" / "brain-design.agent.toml").read_text(encoding="utf-8")
        self.agent = tomllib.loads(self.text)

    def test_agent_is_a_json_function_without_tools_on_sonnet(self) -> None:
        self.assertEqual(self.agent["name"], "brain-design")
        self.assertEqual(self.agent["model"]["model"], "claude-code/sonnet")
        self.assertEqual(self.agent["max_history_messages"], 1)
        self.assertEqual(self.agent["capabilities"]["tools"], [])
        self.assertEqual(self.agent["mcp_servers"], [])
        self.assertIn("keine Werkzeuge", self.agent["model"]["system_prompt"])

    def test_template_holds_no_machine_path_or_key(self) -> None:
        self.assertEqual(self.agent["model"]["base_url"], "<STARTER-PFAD>/brain-design.cmd")
        self.assertIsNone(re.search(r"[A-Za-z]:[\\/]|/Users/|/home/|api[_-]?key|sk-", self.text, re.IGNORECASE))


if __name__ == "__main__":
    unittest.main()
