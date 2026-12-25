import importlib.machinery
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

SCRIPT = Path(__file__).resolve().parents[1] / "bin/.local/bin/labfy-proton-vpn"
loader = importlib.machinery.SourceFileLoader("proton_helper", str(SCRIPT))
spec = importlib.util.spec_from_loader(loader.name, loader)
helper = importlib.util.module_from_spec(spec)
loader.exec_module(helper)


class ProtonIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.api = Mock()
        self.item = helper.PREFIX + "123"
        self.api.NameHasOwner.side_effect = lambda name, **_: name in (
            helper.APP, helper.WATCHER, self.item)
        self.api.GetConnectionUnixProcessID.return_value = 123
        self.api.GetNameOwner.side_effect = lambda name, **_: {
            self.item: ":1.4", ":1.4": ":1.4", ":1.7": ":1.7"
        }[name]

    def test_only_current_proton_pid(self):
        self.assertEqual(helper.proton_item(self.api), self.item)
        self.api.GetConnectionUnixProcessID.side_effect = [123, 456]
        self.assertIsNone(helper.proton_item(self.api))

    def test_registered_well_known_and_unique(self):
        for name in (self.item, ":1.4"):
            self.assertTrue(helper.is_registered(self.api, [name + helper.SNI_PATH], self.item))
        self.assertFalse(helper.is_registered(self.api, [":1.7/StatusNotifierItem"], self.item))

    def test_watcher_restart_registers_existing_item_once(self):
        bus = Mock()
        props, watcher = Mock(), Mock()
        props.Get.side_effect = [[], [self.item + helper.SNI_PATH], []]
        with patch.object(helper, "names_api", return_value=self.api), patch.object(
            helper, "interface", side_effect=[props, watcher, props, props, watcher]
        ):
            self.assertTrue(helper.restore_tray(bus))
            self.assertFalse(helper.restore_tray(bus))
            self.assertTrue(helper.restore_tray(bus))
        self.assertEqual(watcher.RegisterStatusNotifierItem.call_count, 2)

    def test_no_watcher_no_registration(self):
        self.api.NameHasOwner.side_effect = None
        self.api.NameHasOwner.return_value = False
        with patch.object(helper, "names_api", return_value=self.api), patch.object(helper, "interface") as iface:
            self.assertFalse(helper.restore_tray(Mock()))
            iface.assert_not_called()

    def test_menu_only_show(self):
        menu = (0, {}, [(1, {"label": "Se déconnecter"}, []),
                        (7, {"label": "Montrer"}, []),
                        (9, {"label": "Quitter"}, [])])
        self.assertEqual(helper.visibility_action(menu), (7, True))
        self.assertEqual(helper.visibility_action((0, {}, [(4, {"label": "Masquer"}, [])])), (4, False))
        with self.assertRaises(RuntimeError):
            helper.visibility_action((0, {}, [(1, {"label": "Connect"}, [])]))
        with self.assertRaises(RuntimeError):
            helper.visibility_action((0, {}, [(1, {"label": "Show", "enabled": False}, [])]))

    def test_existing_window_no_dbus_action(self):
        with patch.object(helper, "focus_existing", return_value=True), patch.object(helper, "interface") as iface:
            helper.open_existing(Mock(), self.api)
            iface.assert_not_called()

    def test_stale_menu_no_action(self):
        props, menu = Mock(), Mock()
        layout = (0, {}, [(7, {"label": "Montrer"}, [])])
        menu.GetLayout.side_effect = [(1, layout), (2, layout)]
        with patch.object(helper, "focus_existing", return_value=False), patch.object(
            helper, "interface", side_effect=[props, menu]
        ), self.assertRaises(RuntimeError):
            helper.open_existing(Mock(), self.api)
        menu.Event.assert_not_called()


if __name__ == "__main__":
    unittest.main()
