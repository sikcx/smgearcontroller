"""Exercise the tray against a private, simulated StatusNotifierWatcher."""
from gi.repository import Gio, GLib

from app.tray import TrayItem

XML = """<node><interface name="org.kde.StatusNotifierWatcher">
<method name="RegisterStatusNotifierItem"><arg type="s" direction="in"/></method>
</interface></node>"""

bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus",
              "org.freedesktop.DBus", "RequestName",
              GLib.Variant("(su)", ("org.kde.StatusNotifierWatcher", 0)),
              None, Gio.DBusCallFlags.NONE, 3000, None)
loop = GLib.MainLoop()
registered = []
activated = []
errors = []


def register(_bus, _sender, _path, _interface, _method, args, invocation):
    registered.append(args.unpack()[0])
    invocation.return_value(None)


info = Gio.DBusNodeInfo.new_for_xml(XML).interfaces[0]
registration = bus.register_object("/StatusNotifierWatcher", info, register, None, None)
tray = TrayItem(lambda: activated.append(True))


def check():
    if not registered:
        return True
    bus.call(bus.get_unique_name(), "/StatusNotifierItem", "org.freedesktop.DBus.Properties",
             "Get", GLib.Variant("(ss)", ("org.kde.StatusNotifierItem", "IconName")),
             None, Gio.DBusCallFlags.NONE, 2000, None, property_done, None)
    return False


def property_done(connection, result, _data):
    try:
        value = connection.call_finish(result).unpack()[0]
        if value != "gearvr-control-center":
            errors.append(f"Unexpected icon: {value}")
    except Exception as exc:
        errors.append(str(exc))
    bus.call(bus.get_unique_name(), "/StatusNotifierItem", "org.kde.StatusNotifierItem",
             "Activate", GLib.Variant("(ii)", (0, 0)), None, Gio.DBusCallFlags.NONE,
             2000, None, activated_done, None)


def activated_done(connection, result, _data):
    try:
        connection.call_finish(result)
    except Exception as exc:
        errors.append(str(exc))
    loop.quit()


def timeout():
    errors.append("Timed out waiting for tray registration")
    loop.quit()
    return False


GLib.timeout_add(25, check)
GLib.timeout_add_seconds(4, timeout)
loop.run()
tray.close()
bus.unregister_object(registration)
assert not errors, errors
assert registered == ["/StatusNotifierItem"], registered
assert activated == [True], activated
