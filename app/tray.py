"""Optional StatusNotifierItem activation on desktops with a watcher."""
from gi.repository import Gio, GLib

INTERFACE = "org.kde.StatusNotifierItem"
XML = """
<node><interface name="org.kde.StatusNotifierItem">
<method name="Activate"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
<method name="SecondaryActivate"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
<method name="ContextMenu"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
<method name="Scroll"><arg type="i" direction="in"/><arg type="s" direction="in"/></method>
<property name="Category" type="s" access="read"/>
<property name="Id" type="s" access="read"/>
<property name="Title" type="s" access="read"/>
<property name="Status" type="s" access="read"/>
<property name="IconName" type="s" access="read"/>
<property name="ItemIsMenu" type="b" access="read"/>
</interface></node>
"""


class TrayItem:
    def __init__(self, present):
        self.present = present
        self.connection = None
        self.registration = 0
        self.watch = Gio.bus_watch_name(Gio.BusType.SESSION, "org.kde.StatusNotifierWatcher",
                                        Gio.BusNameWatcherFlags.NONE, self.appeared, self.vanished)

    def appeared(self, connection, _name, _owner):
        if not self.registration:
            info = Gio.DBusNodeInfo.new_for_xml(XML).interfaces[0]
            self.registration = connection.register_object(
                "/StatusNotifierItem", info, self.method, self.get_property, None)
            self.connection = connection
        connection.call("org.kde.StatusNotifierWatcher", "/StatusNotifierWatcher",
                        "org.kde.StatusNotifierWatcher", "RegisterStatusNotifierItem",
                        GLib.Variant("(s)", ("/StatusNotifierItem",)), None,
                        Gio.DBusCallFlags.NONE, 3000, None, None, None)

    def vanished(self, _connection, _name):
        self.unregister()

    def method(self, _connection, _sender, _path, _interface, name, _args, invocation):
        if name in ("Activate", "SecondaryActivate", "ContextMenu"):
            self.present()
        invocation.return_value(None)

    def get_property(self, _connection, _sender, _path, _interface, name):
        values = {"Category": "Hardware", "Id": "gearvr-control-center",
                  "Title": "Gear VR Control Center", "Status": "Active",
                  "IconName": "gearvr-control-center"}
        if name == "ItemIsMenu":
            return GLib.Variant("b", False)
        if name in values:
            return GLib.Variant("s", values[name])
        return None

    def close(self):
        Gio.bus_unwatch_name(self.watch)
        self.unregister()

    def unregister(self):
        if self.registration and self.connection:
            try:
                self.connection.unregister_object(self.registration)
            except GLib.Error:
                pass
        self.registration = 0
        self.connection = None
