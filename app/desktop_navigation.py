"""Searchable category navigation for the GTK control center."""
import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk


def matches(query, category, title, keywords):
    text = f"{category} {title} {keywords}".casefold()
    return all(word in text for word in query.casefold().split())


class Navigation(Gtk.Box):
    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=18)
        self.set_vexpand(True)
        self.entries = []
        self.groups = {}
        self.current = -1
        self.on_change = None

        sidebar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        sidebar.set_size_request(220, -1)
        sidebar.set_margin_top(10)
        sidebar.set_margin_start(8)
        sidebar.set_margin_bottom(10)
        self.append(sidebar)
        self.search = Gtk.SearchEntry(placeholder_text="Search pages…")
        self.search.set_margin_start(4)
        self.search.set_margin_end(4)
        self.search.set_margin_bottom(8)
        self.search.set_tooltip_text("Search categories and settings (Ctrl+K)")
        sidebar.append(self.search)
        sidebar_heading = Gtk.Label(label="WORKSPACE", xalign=0)
        sidebar_heading.add_css_class("section-eyebrow")
        sidebar_heading.set_margin_start(8)
        sidebar_heading.set_margin_top(8)
        sidebar.append(sidebar_heading)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_vexpand(True)
        sidebar.append(scroll)
        self.list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        self.list.add_css_class("navigation-sidebar")
        scroll.set_child(self.list)
        self.stack = Gtk.Stack(hexpand=True, vexpand=True)
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_margin_top(10)
        self.stack.set_margin_end(10)
        self.stack.set_margin_bottom(10)
        self.append(self.stack)
        self.empty = Gtk.Label(label="No matching settings. Try another search.", wrap=True)
        self.stack.add_named(self.empty, "empty")
        self.list.connect("row-selected", self.selected)
        self.search.connect("search-changed", self.filter)

    def key_pressed(self, _controller, key, _code, modifiers):
        from gi.repository import Gdk
        if modifiers & Gdk.ModifierType.CONTROL_MASK and key in (Gdk.KEY_k, Gdk.KEY_K):
            self.search.grab_focus()
            return True
        return False

    def add_page(self, page, category, title, keywords=""):
        if category not in self.groups:
            heading = Gtk.ListBoxRow(selectable=False, activatable=False)
            label = Gtk.Label(label=category, xalign=0)
            label.add_css_class("section-eyebrow")
            label.set_margin_top(16)
            label.set_margin_start(8)
            label.set_margin_bottom(4)
            heading.set_child(label)
            self.list.append(heading)
            self.groups[category] = heading
        index = len(self.entries)
        row = Gtk.ListBoxRow()
        item = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        item.set_margin_top(7)
        item.set_margin_bottom(7)
        item.set_margin_start(8)
        item.set_margin_end(6)
        icon_names = {
            "Overview": "view-grid-symbolic",
            "Live telemetry": "utilities-system-monitor-symbolic",
            "Sensitivity": "input-mouse-symbolic",
            "Axes & calibration": "preferences-system-symbolic",
            "Touchpad": "input-mouse-symbolic",
            "Scrolling": "go-down-symbolic",
            "Button mapping": "input-gaming-symbolic",
            "Live input test": "applications-science-symbolic",
            "Offline self-tests": "check-round-outline-symbolic",
        }
        icon = Gtk.Image.new_from_icon_name(icon_names.get(title, "preferences-other-symbolic"))
        icon.add_css_class("navigation-icon")
        item.append(icon)
        label = Gtk.Label(label=title, xalign=0)
        label.set_hexpand(True)
        item.append(label)
        row.set_child(item)
        row.page_index = index
        self.list.append(row)
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        content.set_hexpand(True)
        content.set_vexpand(True)
        heading = Gtk.Label(label=title, xalign=0)
        heading.add_css_class("title-2")
        content.append(heading)
        page.set_hexpand(True)
        page.set_vexpand(True)
        content.append(page)
        self.stack.add_named(content, str(index))
        self.entries.append((category, title, keywords, row))
        if index == 0:
            self.list.select_row(row)
        return index

    def selected(self, _list, row):
        if row is None or not hasattr(row, "page_index"):
            return
        self.current = row.page_index
        self.stack.set_visible_child_name(str(self.current))
        if self.on_change:
            self.on_change(self.current)

    def filter(self, _entry):
        query = self.search.get_text()
        visible = []
        categories = set()
        for category, title, keywords, row in self.entries:
            show = matches(query, category, title, keywords)
            row.set_visible(show)
            if show:
                visible.append(row)
                categories.add(category)
        for category, heading in self.groups.items():
            heading.set_visible(category in categories)
        if not visible:
            self.list.unselect_all()
            self.current = -1
            self.stack.set_visible_child_name("empty")
        elif not any(row.page_index == self.current for row in visible):
            self.list.select_row(visible[0])

    def get_current_page(self):
        return self.current

    def set_current_page(self, index):
        self.list.select_row(self.entries[index][3])
