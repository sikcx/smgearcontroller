"""StatusNotifierItem with a DBusMenu context menu."""
from gi.repository import Gio, GLib

INTERFACE = "org.kde.StatusNotifierItem"
MENU_INTERFACE = "com.canonical.dbusmenu"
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
<property name="Menu" type="o" access="read"/>
</interface></node>
"""
MENU_XML = """
<node><interface name="com.canonical.dbusmenu">
<method name="GetLayout">
 <arg type="i" direction="in"/><arg type="i" direction="in"/><arg type="as" direction="in"/>
 <arg type="u" direction="out"/><arg type="(ia{sv}av)" direction="out"/><arg type="u" direction="out"/>
</method>
<method name="GetGroupProperties">
 <arg type="ai" direction="in"/><arg type="as" direction="in"/>
 <arg type="a(ia{sv})" direction="out"/>
</method>
<method name="GetProperty">
 <arg type="i" direction="in"/><arg type="s" direction="in"/><arg type="v" direction="out"/>
</method>
<method name="Event">
 <arg type="i" direction="in"/><arg type="s" direction="in"/><arg type="v" direction="in"/><arg type="u" direction="in"/>
</method>
<method name="AboutToShow"><arg type="i" direction="in"/><arg type="b" direction="out"/></method>
<signal name="LayoutUpdated"><arg type="u"/><arg type="i"/></signal>
<property name="Version" type="u" access="read"/>
<property name="TextDirection" type="s" access="read"/>
<property name="Status" type="s" access="read"/>
</interface></node>
"""


class TrayItem:
    def __init__(self, present, quit_app):
        self.present = present
        self.quit_app = quit_app
        self.connection = None
        self.registration = 0
        self.menu_registration = 0
        self.watch = Gio.bus_watch_name(
            Gio.BusType.SESSION, "org.kde.StatusNotifierWatcher",
            Gio.BusNameWatcherFlags.NONE, self.appeared, self.vanished)

    def appeared(self, connection, _name, _owner):
        self.connection = connection
        if not self.registration:
            info = Gio.DBusNodeInfo.new_for_xml(XML).interfaces[0]
            self.registration = connection.register_object(
                "/StatusNotifierItem", info, self.method, self.get_property, None)
            menu_info = Gio.DBusNodeInfo.new_for_xml(MENU_XML).interfaces[0]
            self.menu_registration = connection.register_object(
                "/Menu", menu_info, self.menu_method, self.menu_property, None)
        connection.call(
            "org.kde.StatusNotifierWatcher", "/StatusNotifierWatcher",
            "org.kde.StatusNotifierWatcher", "RegisterStatusNotifierItem",
            GLib.Variant("(s)", ("/StatusNotifierItem",)), None,
            Gio.DBusCallFlags.NONE, 3000, None, None, None)

    def vanished(self, _connection, _name):
        self.unregister()

    def method(self, _connection, _sender, _path, _interface, name, _args, invocation):
        if name in ("Activate", "SecondaryActivate"):
            self.present()
        invocation.return_value(None)

    def get_property(self, _connection, _sender, _path, _interface, name):
        values = {
            "Category": GLib.Variant("s", "Hardware"),
            "Id": GLib.Variant("s", "gearvr-control-center"),
            "Title": GLib.Variant("s", "GVR Control Deck"),
            "Status": GLib.Variant("s", "Active"),
            "IconName": GLib.Variant("s", "gearvr-control-center"),
            "ItemIsMenu": GLib.Variant("b", False),
            "Menu": GLib.Variant("o", "/Menu"),
        }
        return values.get(name)

    def menu_method(self, _connection, _sender, _path, _interface, name, args, invocation):
        if name == "GetLayout":
            props = {
                "label": GLib.Variant("s", "Close and quit"),
                "enabled": GLib.Variant("b", True),
                "visible": GLib.Variant("b", True),
            }
            child = (1, props, [])
            root = (0, {}, [GLib.Variant("(ia{sv}av)", child)])
            invocation.return_value(GLib.Variant("(u(ia{sv}av)u)", (1, root, 1)))
        elif name == "GetGroupProperties":
            invocation.return_value(GLib.Variant("(a(ia{sv}))", ([],)))
        elif name == "GetProperty":
            item_id, prop = args.unpack()
            if item_id == 1 and prop == "label":
                invocation.return_value(GLib.Variant("(v)", (GLib.Variant("s", "Close and quit"),)))
            else:
                invocation.return_dbus_error("com.canonical.dbusmenu.Error.UnknownProperty", prop)
        elif name == "Event":
            item_id, event, _data, _timestamp = args.unpack()
            if item_id == 1 and event == "clicked":
                self.quit_app()
            invocation.return_value(None)
        elif name == "AboutToShow":
            invocation.return_value(GLib.Variant("(b)", (False,)))
        else:
            invocation.return_dbus_error("org.freedesktop.DBus.Error.UnknownMethod", name)

    def menu_property(self, _connection, _sender, _path, _interface, name):
        values = {
            "Version": GLib.Variant("u", 3),
            "TextDirection": GLib.Variant("s", "ltr"),
            "Status": GLib.Variant("s", "normal"),
        }
        return values.get(name)

    def close(self):
        Gio.bus_unwatch_name(self.watch)
        self.unregister()

    def unregister(self):
        if self.registration and self.connection:
            try:
                self.connection.unregister_object(self.registration)
            except GLib.Error:
                pass
        if self.menu_registration and self.connection:
            try:
                self.connection.unregister_object(self.menu_registration)
            except GLib.Error:
                pass
        self.registration = 0
        self.menu_registration = 0
        self.connection = None
