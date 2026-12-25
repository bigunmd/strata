// Generic GTK primitives for the Rattle display list. No app or tab policy.
#pragma once
#include <gtk/gtk.h>
#include <gio/gunixinputstream.h>
#include <poll.h>
#include <string>
#include <vector>

namespace desktop {
using std::string;
using Byte = unsigned char;
// Wire operations emitted by desktop/src/view.rt.
enum Operation : Byte {
    EndFrame = 0, Row = 1, Column = 2, EndBox = 3, Label = 4, Button = 5,
    Visible = 6, Enabled = 7, Brand = 8, Address = 9, WindowTitle = 10,
    Stack = 11, Active = 12, Caption = 13, ShowPage = 14, Prompt = 15,
    CreatePage = 16, DestroyPage = 17, Launch = 18, CancelJob = 19,
    Deliver = 20, ShowError = 21, Reject = 22, Issue = 23, Manage = 24, Permissions = 25,
    Indicator = 26, Persist = 27, IconAction = 28, Menu = 29, Table = 30, TaskState = 31, FilesPanel = 32, BrowsePage = 33
};
static GSubprocess *controller;
static GtkWidget *window, *stack, *prompt, *pages[7], *widgets[80];
static std::vector<GtkWidget *> parents;
static bool dispatch(Byte event, Byte slot);

// The trusted controller writes a bounded stream. Never wait indefinitely on GTK.
struct Frame {
    int fd = g_unix_input_stream_get_fd(G_UNIX_INPUT_STREAM(g_subprocess_get_stdout_pipe(controller)));
    gint64 deadline = g_get_monotonic_time() + G_TIME_SPAN_SECOND;
    Byte buffer[4096];
    int pos = 0, used = 0, left = 8192;
    Byte next() {
        if (--left < 0) g_error("Oversized display list");
        if (pos == used) {
            pollfd pipe{fd, POLLIN, 0};
            int ms = int((deadline - g_get_monotonic_time()) / 1000);
            if (ms < 0 || poll(&pipe, 1, ms) <= 0 || (used = read(fd, buffer, sizeof buffer)) <= 0)
                g_error("No reply from the Rattle controller");
            pos = 0;
        }
        return buffer[pos++];
    }
    string text() {
        string value;
        while (Byte c = next()) value += char(c);
        if (!g_utf8_validate(value.c_str(), -1, nullptr)) g_error("Invalid display text");
        return value;
    }
};

static GtkWidget *identify(GtkWidget *w, Byte id, const string &style) {
    if (id >= G_N_ELEMENTS(widgets) || (id && widgets[id])) g_error("Invalid widget ID");
    if (id) widgets[id] = w;
    gtk_widget_set_name(w, style.c_str());
    return w;
}

static void append(GtkWidget *child, bool grow = false) {
    if (parents.empty()) g_error("Missing parent");
    GtkWidget *parent = parents.back();
    if (parent == stack) {
        auto *scroll = gtk_scrolled_window_new(nullptr, nullptr);
        gtk_container_add(GTK_CONTAINER(scroll), child);
        gtk_widget_show(scroll);
        pages[0] = scroll;
        gtk_stack_add_named(GTK_STACK(stack), scroll, "home");
    } else {
        gtk_box_pack_start(GTK_BOX(parent), child, grow, grow, 0);
    }
    gtk_widget_show(child);
}

static void describe(GtkWidget *item, const string &tip) {
    gtk_widget_set_tooltip_text(item, tip.c_str());
    atk_object_set_name(gtk_widget_get_accessible(item), tip.c_str());
}

static void click(GtkButton *button, gpointer data) {
    auto binding = GPOINTER_TO_UINT(data);
    if (binding) {
        if (auto *popup = gtk_widget_get_ancestor(GTK_WIDGET(button), GTK_TYPE_POPOVER))
            gtk_popover_popdown(GTK_POPOVER(popup));
        dispatch(binding >> 8, binding & 255);
        return;
    }
    auto *item = GTK_WIDGET(button);
    if (auto *open = g_object_get_data(G_OBJECT(item), "details")) {
        gtk_popover_popdown(GTK_POPOVER(open));
        return;
    }
    auto *popover = gtk_popover_new(item);
    g_object_set_data(G_OBJECT(item), "details", popover);
    gtk_widget_set_name(popover, "strata-popover");
    auto *panel = gtk_box_new(GTK_ORIENTATION_VERTICAL, 10);
    gtk_widget_set_name(panel, "details");
    auto *label = gtk_label_new(atk_object_get_name(gtk_widget_get_accessible(item)));
    gtk_label_set_line_wrap(GTK_LABEL(label), TRUE);
    gtk_label_set_max_width_chars(GTK_LABEL(label), 34);
    gtk_container_add(GTK_CONTAINER(panel), label);
    auto action = g_object_get_data(G_OBJECT(item), "action");
    if (action) {
        string title = (GPOINTER_TO_UINT(action)>>8 == 35 ? "Allow " : "Revoke ") + string(gtk_button_get_label(button));
        auto *revoke = gtk_button_new_with_label(title.c_str());
        g_signal_connect(revoke, "clicked", G_CALLBACK(click), action);
        gtk_container_add(GTK_CONTAINER(panel), revoke);
    }
    gtk_container_add(GTK_CONTAINER(popover), panel);
    g_signal_connect(popover, "closed", G_CALLBACK(+[](GtkPopover *view, gpointer source) {
        g_object_set_data(G_OBJECT(source), "details", nullptr);
        g_idle_add_full(G_PRIORITY_DEFAULT_IDLE, +[](gpointer closed) -> gboolean {
            gtk_widget_destroy(GTK_WIDGET(closed));
            return G_SOURCE_REMOVE;
        }, g_object_ref(view), g_object_unref);
    }), item);
    gtk_widget_show_all(popover);
    gtk_popover_popup(GTK_POPOVER(popover));
}

static void status_icon(GtkWidget *w, Byte op, Frame &frame) {
    Byte state = frame.next();
    unsigned action = 0;
    if (op == Indicator) {
        action = unsigned(frame.next()) << 8;
        action |= frame.next();
    }
    string tip = frame.text();
    if (op == Indicator) gtk_widget_show(w);
    g_object_set_data(G_OBJECT(w), "action", GUINT_TO_POINTER(action));
    if (auto *old = atk_object_get_name(gtk_widget_get_accessible(w)); old && tip == old) return;
    if (auto *open = g_object_get_data(G_OBJECT(w), "details"))
        gtk_popover_popdown(GTK_POPOVER(open));
    GtkWidget *image;
    if (op == IconAction) {
        gtk_widget_set_name(w, state == 4 ? "discard" : "icon-action");
        gtk_button_set_label(GTK_BUTTON(w), nullptr);
        image = gtk_image_new_from_icon_name(state == 1 ? "view-refresh-symbolic" : state == 2 ? "edit-undo-symbolic" :
                                             state == 5 ? "folder-download-symbolic" : state == 3 ? "folder-symbolic" : "user-trash-symbolic",
                                             GTK_ICON_SIZE_MENU);
    } else if (state == 1) {
        gtk_widget_set_name(w, "shield");
        gtk_button_set_label(GTK_BUTTON(w), nullptr);
        image = gtk_image_new_from_file("build/ui/verified.svg");
    } else {
        static const char *styles[] = {"locked", "granted", "once", "saved"};
        static const char *icons[] = {"changes-prevent-symbolic", "object-select-symbolic",
                                      "document-open-recent-symbolic", "starred-symbolic"};
        if (state < 2 || state > 5) g_error("Invalid access indicator");
        gtk_widget_set_name(w, styles[state - 2]);
        image = gtk_image_new_from_icon_name(icons[state - 2], GTK_ICON_SIZE_MENU);
    }
    gtk_button_set_always_show_image(GTK_BUTTON(w), true);
    gtk_button_set_image(GTK_BUTTON(w), image);
    gtk_widget_show(image);
    describe(w, tip);
}

#include "tasks.hpp"

static void widget(Byte op, Frame &frame) {
    if (op == EndBox) {
        if (parents.size() < 2) g_error("Unbalanced display list");
        parents.pop_back();
        return;
    }
    if (op == Brand) {
        auto *icon = gdk_pixbuf_new_from_file_at_scale("assets/strata.svg", 28, 28, true, nullptr);
        if (!icon) g_error("Missing Strata icon");
        append(identify(gtk_image_new_from_pixbuf(icon), 0, "brand"));
        g_object_unref(icon);
        return;
    }
    if (op == WindowTitle) {
        gtk_window_set_title(GTK_WINDOW(window), frame.text().c_str());
        return;
    }
    if (op == Stack) {
        stack = gtk_stack_new();
        append(stack, true);
        parents.push_back(stack);
        return;
    }
    Byte id = frame.next();
    if (op == Table) {
        tasks.layout(frame);
    } else if (op == TaskState) {
        tasks.patch(id, frame);
    } else if (op == Menu) {
        auto *menu = identify(gtk_menu_button_new(), id, "menu");
        gtk_button_set_image(GTK_BUTTON(menu), gtk_image_new_from_icon_name("open-menu-symbolic", GTK_ICON_SIZE_BUTTON));
        describe(menu, frame.text());
        auto *popup = gtk_popover_new(menu);
        gtk_widget_set_name(popup, "strata-popover");
        auto *items = gtk_box_new(GTK_ORIENTATION_VERTICAL, 4);
        gtk_widget_set_name(items, "app-menu");
        gtk_container_add(GTK_CONTAINER(popup), items);
        gtk_menu_button_set_popover(GTK_MENU_BUTTON(menu), popup);
        gtk_widget_show(items);
        append(menu);
        parents.push_back(items);
    } else if (op == Row || op == Column) {
        int gap = frame.next();
        bool grow = frame.next();
        auto *box = gtk_box_new(op == Row ? GTK_ORIENTATION_HORIZONTAL : GTK_ORIENTATION_VERTICAL, gap);
        append(identify(box, id, frame.text()), grow);
        parents.push_back(box);
    } else if (op == Label) {
        bool grow = frame.next();
        string style = frame.text();
        auto *label = identify(gtk_label_new(frame.text().c_str()), id, style);
        gtk_label_set_xalign(GTK_LABEL(label), style == "badge" ? .5 : 0);
        gtk_label_set_line_wrap(GTK_LABEL(label), style == "hint");
        if (style == "hint") gtk_label_set_max_width_chars(GTK_LABEL(label), 72);
        append(label, grow);
    } else if (op == Button) {
        unsigned event = frame.next(), slot = frame.next();
        string style = frame.text(), title = frame.text();
        GtkWidget *item;
        if (style == "close" || style == "plus") {
            item = gtk_button_new_from_icon_name(style == "close" ? "window-close-symbolic" : "list-add-symbolic",
                                                GTK_ICON_SIZE_MENU);
            if (slot && slot < 6) title += " " + std::to_string(slot);
            atk_object_set_name(gtk_widget_get_accessible(item), title.c_str());
            gtk_widget_set_tooltip_text(item, title.c_str());
        } else {
            item = gtk_button_new_with_label(title.c_str());
            if (style == "menu-library" || style == "menu-tasks" || style == "task-link") {
                const char *icon = style == "menu-library" ? "view-grid-symbolic" : "view-list-symbolic";
                gtk_button_set_image(GTK_BUTTON(item), gtk_image_new_from_icon_name(icon, GTK_ICON_SIZE_MENU));
                gtk_button_set_always_show_image(GTK_BUTTON(item), TRUE);
                gtk_widget_set_halign(item, GTK_ALIGN_FILL);
            }
            if (style == "select") {
                auto *label = GTK_LABEL(gtk_bin_get_child(GTK_BIN(item)));
                gtk_label_set_ellipsize(label, PANGO_ELLIPSIZE_MIDDLE);
                gtk_label_set_max_width_chars(label, 16);
            }
        }
        gtk_widget_set_valign(item, GTK_ALIGN_CENTER);
        g_signal_connect(item, "clicked", G_CALLBACK(click), GUINT_TO_POINTER((event << 8) | slot));
        append(identify(item, id, style));
    } else if (op == Address) {
        auto *entry = identify(gtk_entry_new(), id, "location");
        gtk_editable_set_editable(GTK_EDITABLE(entry), FALSE);
        gtk_entry_set_icon_from_icon_name(GTK_ENTRY(entry), GTK_ENTRY_ICON_PRIMARY, "computer-symbolic");
        atk_object_set_name(gtk_widget_get_accessible(entry), frame.text().c_str());
        append(entry, true);
    } else {
        if (id >= G_N_ELEMENTS(widgets) || !widgets[id]) g_error("Missing widget");
        auto *w = widgets[id];
        if (op == Indicator || op == IconAction) status_icon(w, op, frame);
        else if (op == Visible) gtk_widget_set_visible(w, frame.next());
        else if (op == Enabled) gtk_widget_set_sensitive(w, frame.next());
        else if (op == Active) {
            auto style = gtk_widget_get_style_context(w);
            if (frame.next()) gtk_style_context_add_class(style, "active");
            else gtk_style_context_remove_class(style, "active");
        } else if (op == Caption) {
            string title = frame.text();
            if (auto number = frame.next()) title += "  " + std::to_string(number);
            if (GTK_IS_ENTRY(w)) gtk_entry_set_text(GTK_ENTRY(w), title.c_str());
            else if (GTK_IS_BUTTON(w)) gtk_button_set_label(GTK_BUTTON(w), title.c_str());
            else gtk_label_set_text(GTK_LABEL(w), title.c_str());
        } else g_error("Unknown display command");
    }
}
}
