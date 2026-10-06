#!/usr/bin/env python3
"""TEST_ONLY : un processus, deux fenêtres Wayland au même app_id et même titre.

L'ordre expérimental n'est PAS une identité persistante des fenêtres.
"""
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk

GLib.set_prgname("TEST_ONLY_MULTI")
windows = []


def create():
    window = Gtk.Window(title="TEST_ONLY")
    window.set_default_size(320, 240)
    window.add(Gtk.Label(label="Fenêtre synthétique TEST_ONLY"))
    window.show_all()
    windows.append(window)
    return False


create()
GLib.timeout_add(500, create)
GLib.timeout_add_seconds(120, Gtk.main_quit)
Gtk.main()
