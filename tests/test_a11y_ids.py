import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from omarchy_cu import a11y, core, pause, server


class Node:
    def __init__(self, name, role, children=(), actions=None):
        self.name = name
        self.role = role
        self.path = f"/org/a11y/atspi/accessible/{id(self)}"
        self.children = children
        self.actions = actions

    def get_state_set(self):
        return SimpleNamespace(contains={"SHOWING", "SENSITIVE"}.__contains__)

    def get_name(self):
        return self.name

    def get_role_name(self):
        return self.role

    def get_child_count(self):
        return len(self.children)

    def get_child_at_index(self, index):
        return self.children[index] if 0 <= index < len(self.children) else None

    def get_component_iface(self):
        return None

    def get_editable_text_iface(self):
        return None

    def get_action_iface(self):
        return self if self.actions is not None else None

    def get_action_name(self, index):
        return "press"

    def get_n_actions(self):
        return 1

    def do_action(self, index):
        self.actions.append(self.name)
        return True


class UiSnapshotTest(unittest.TestCase):
    def setUp(self):
        state = self.enterContext(tempfile.TemporaryDirectory(prefix="omarchy-cu-a11y-"))
        self.state = Path(state)
        self.ids = self.state / "ui-ids.json"
        self.actions = []
        self.windows = {
            addr: {"address": addr, "class": "app", "title": title, "box": [0, 0, 800, 600], "pid": 42}
            for addr, title in (("0xa", "First"), ("0xb", "Second"))
        }
        self.first = Node("First", "frame", (
            Node("Expand panel", "push button", actions=self.actions),
            Node("Collapse panel", "push button", actions=self.actions),
        ))
        self.second = Node("Second", "frame", (Node("Other window", "push button", actions=self.actions),))
        app = Node("app", "application", (self.first, self.second))
        self.enterContext(patch.dict(os.environ, {"HOME": state, "XDG_CACHE_HOME": state}))
        self.enterContext(patch.object(core, "CACHE", self.state))
        self.enterContext(patch.object(core, "ACTIVITY_FILE", self.state / "activity"))
        self.enterContext(patch.object(core, "INDICATOR", False))
        self.enterContext(patch.object(core, "scale_factor", return_value=1))
        self.enterContext(patch.object(core.Hypr, "_sock", return_value="instance-a"))
        self.enterContext(patch.object(a11y, "IDS_FILE", self.ids))
        self.enterContext(patch.object(a11y, "_atspi", return_value=SimpleNamespace(
            StateType=SimpleNamespace(**{name: name for name in (
                "SHOWING", "SENSITIVE", "FOCUSED", "CHECKED", "SELECTED", "PRESSED", "EXPANDED", "EDITABLE"
            )}),
        )))
        self.enterContext(patch.object(a11y, "_app_for_window", return_value=app))
        self.enterContext(patch.object(a11y, "_resolve_window", side_effect=lambda addr: self.windows[addr or "0xa"]))

    def call(self, name, **arguments):
        request = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                   "params": {"name": name, "arguments": arguments}}
        reply = server._handle(request)["result"]
        return reply["isError"], reply["content"][0]["text"]

    def tree_id(self, window="0xa", query=""):
        error, tree = self.call("ui_tree", window=window, query=query)
        self.assertFalse(error, tree)
        return tree.splitlines()[1].split("]", 1)[0].lstrip("[")

    def action(self, element_id, **arguments):
        return self.call("ui_action", id=element_id, screenshot=False, **arguments)

    def test_refined_query_invalidates_old_id_in_the_same_window(self):
        old = self.tree_id(query="expand")
        current = self.tree_id(query="collapse")
        self.assertTrue(self.action(old, window="0xa")[0])
        self.assertEqual(self.actions, [])
        self.assertFalse(self.action(current, window="0xa")[0])
        self.assertEqual(self.actions, ["Collapse panel"])

    def test_another_window_cannot_retarget_an_old_id_without_a_selector(self):
        old = self.tree_id(query="expand")
        current = self.tree_id(window="0xb")
        self.assertTrue(self.action(old)[0])
        self.assertTrue(self.action(current, window="0xa")[0])
        self.assertEqual(self.actions, [])
        self.assertFalse(self.action(current)[0])
        self.assertEqual(self.actions, ["Other window"])

    def test_snapshot_is_rejected_in_another_compositor_with_the_same_address(self):
        old = self.tree_id(query="expand")
        with patch.object(core.Hypr, "_sock", return_value="instance-b"):
            self.assertTrue(self.action(old, window="0xa")[0])
        self.assertEqual(self.actions, [])

    def test_legacy_short_id_is_rejected_and_explicit_raw_path_still_works(self):
        self.ids.write_text(json.dumps({"address": "0xa", "ids": {"e1": ["0.0", "push button", "Expand panel"]}}))
        self.assertTrue(self.action("e1")[0])
        self.assertEqual(self.actions, [])
        self.assertFalse(self.action("0.0", window="0xa")[0])
        self.assertEqual(self.actions, ["Expand panel"])

    def test_a_tree_without_accessible_elements_invalidates_the_previous_snapshot(self):
        old = self.tree_id(query="expand")
        with patch.object(a11y, "_app_for_window", return_value=None):
            self.assertFalse(self.call("ui_tree", window="0xa")[0])
        self.assertTrue(self.action(old, window="0xa")[0])
        self.assertEqual(self.actions, [])

    def test_explicit_window_limits_raw_path_to_its_frame(self):
        error, _ = self.action("0.0", window="0xb")
        self.assertTrue(error)
        self.assertEqual(self.actions, [])

    def test_replacement_with_the_same_role_and_name_has_a_different_identity(self):
        eid = self.tree_id(query="expand")
        replacement = Node("Expand panel", "push button", actions=self.actions)
        self.first.children = (replacement, self.first.children[1])
        self.assertTrue(self.action(eid)[0])
        self.assertEqual(self.actions, [])

    def test_atspi_checks_pause_after_resolving_the_target(self):
        eid = self.tree_id(query="expand")
        resolve = a11y._node_by_path

        def pause_after_lookup(*args):
            node = resolve(*args)
            pause.set_paused(True)
            return node

        with patch.object(a11y, "_node_by_path", side_effect=pause_after_lookup):
            error, text = self.action(eid)
        self.assertTrue(error)
        self.assertIn("PAUSED", text)
        self.assertEqual(self.actions, [])
