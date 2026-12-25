// Native file dialogs never expose a path or a file operation to WebKit.
// Included in namespace desktop. Open dialogs only after consuming a complete frame.
struct FilePanel {
    Byte index;
    bool busy;
    string title, labels[4], actions[6], notice;

    FilePanel(Byte slot, Frame &frame) : index(slot), busy(frame.next()), title(frame.text()) {
        for (auto &label : labels) label = frame.text();
        for (auto &action : actions) action = frame.text();
        notice = frame.text();
    }

    static void reveal(const string &path) {
        if (g_getenv("WSL_DISTRO_NAME")) {
            gchar *explorer = g_find_program_in_path("explorer.exe");
            if (explorer) {
                auto *convert = g_subprocess_new(G_SUBPROCESS_FLAGS_STDOUT_PIPE, nullptr,
                                                 "wslpath", "-w", path.c_str(), nullptr);
                gchar *native = nullptr;
                bool ok = convert && g_subprocess_communicate_utf8(convert, nullptr, nullptr, &native, nullptr, nullptr)
                          && g_subprocess_get_successful(convert) && native && *native;
                auto *open = ok ? g_subprocess_new(G_SUBPROCESS_FLAGS_NONE, nullptr, explorer, g_strchomp(native), nullptr) : nullptr;
                g_free(native);
                g_free(explorer);
                if (convert) g_object_unref(convert);
                if (open) { g_object_unref(open); return; }
            }
        }
        auto *uri = g_filename_to_uri(path.c_str(), nullptr, nullptr);
        bool opened = uri && g_app_info_launch_default_for_uri(uri, nullptr, nullptr);
        g_free(uri);
        if (!opened) throw std::runtime_error("No file manager available. Copy the folder path instead.");
    }

    static bool confirm(const string &action, const string &note) {
        auto *dialog = gtk_message_dialog_new(GTK_WINDOW(window), GTK_DIALOG_MODAL, GTK_MESSAGE_QUESTION,
                                             GTK_BUTTONS_CANCEL, "%s", action.c_str());
        gtk_message_dialog_format_secondary_text(GTK_MESSAGE_DIALOG(dialog), "%s", note.c_str());
        gtk_widget_set_name(dialog, "consent");
        gtk_dialog_add_button(GTK_DIALOG(dialog), action.c_str(), GTK_RESPONSE_ACCEPT);
        gtk_dialog_set_default_response(GTK_DIALOG(dialog), GTK_RESPONSE_CANCEL);
        bool accepted = gtk_dialog_run(GTK_DIALOG(dialog)) == GTK_RESPONSE_ACCEPT;
        gtk_widget_destroy(dialog);
        return accepted;
    }

    static string choose(GtkFileChooserAction type, const string &title, const string &name = "") {
        auto *dialog = gtk_file_chooser_dialog_new(title.c_str(), GTK_WINDOW(window), type, "Cancel", GTK_RESPONSE_CANCEL,
             type == GTK_FILE_CHOOSER_ACTION_SAVE ? "Export" : "Review", GTK_RESPONSE_ACCEPT, nullptr);
        auto *chooser = GTK_FILE_CHOOSER(dialog);
        gtk_file_chooser_set_local_only(chooser, TRUE);
        gtk_file_chooser_set_current_folder(chooser, g_get_home_dir());
        if (!name.empty()) gtk_file_chooser_set_current_name(chooser, name.c_str());
        gchar *file = gtk_dialog_run(GTK_DIALOG(dialog)) == GTK_RESPONSE_ACCEPT
                    ? gtk_file_chooser_get_filename(chooser) : nullptr;
        string path = file ? file : "";
        g_free(file);
        gtk_widget_destroy(dialog);
        return path;
    }

    int panel(const Package &app, const string &path, const string &feedback, bool custom,
              const string &save, size_t cache) const {
        auto *dialog = gtk_dialog_new_with_buttons(title.c_str(), GTK_WINDOW(window), GTK_DIALOG_MODAL,
                                                  "Close", GTK_RESPONSE_CLOSE, nullptr);
        gtk_widget_set_name(dialog, "storage");
        auto *body = gtk_dialog_get_content_area(GTK_DIALOG(dialog));
        gtk_container_set_border_width(GTK_CONTAINER(body), 20);
        gtk_box_set_spacing(GTK_BOX(body), 14);
        auto label = [](GtkWidget *parent, const string &text, const char *style) {
            auto *w = gtk_label_new(text.c_str());
            gtk_widget_set_name(w, style);
            gtk_label_set_xalign(GTK_LABEL(w), 0);
            gtk_container_add(GTK_CONTAINER(parent), w);
            return w;
        };
        label(body, app.caption(), "heading");
        auto *stats = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 12);
        gtk_widget_set_name(stats, "capacity");
        gtk_box_set_homogeneous(GTK_BOX(stats), TRUE);
        gtk_container_add(GTK_CONTAINER(body), stats);
        size_t sizes[] = {app.raw.size(), save.size(), cache, app.raw.size() + save.size() + cache};
        for (int i = 0; i < 4; ++i) {
            auto *col = gtk_box_new(GTK_ORIENTATION_VERTICAL, 4);
            gtk_container_add(GTK_CONTAINER(stats), col);
            label(col, labels[i], "hint");
            auto *pretty = g_format_size_full(sizes[i], G_FORMAT_SIZE_IEC_UNITS);
            string limit = i == 1 ? " / 64 KiB" : i == 2 ? " / 256 KiB" : "";
            auto *metric = label(col, string(pretty) + limit, i == 3 ? "total" : "metric");
            g_free(pretty);
            string exact = std::to_string(sizes[i]) + " B";
            if (i == 3) exact += " (active content only)";
            gtk_widget_set_tooltip_text(metric, exact.c_str());
        }
        auto *location = GTK_LABEL(label(body, path, "path"));
        gtk_label_set_selectable(location, TRUE);
        gtk_label_set_line_wrap(location, TRUE);
        gtk_label_set_line_wrap_mode(location, PANGO_WRAP_CHAR);
        gtk_label_set_max_width_chars(location, 72);
        auto *row = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 8);
        gtk_container_add(GTK_CONTAINER(body), row);
        for (int i = 0; i < 6; ++i) {
            if (i == 2 && !custom) continue;
            if (i == 4 && app.schema.empty()) continue;
            if (i == 3) {
                row = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 8);
                gtk_container_add(GTK_CONTAINER(body), row);
            }
            auto *control = gtk_button_new_with_label(actions[i].c_str());
            gtk_widget_set_sensitive(control, i == 0 || (i == 3 ? !save.empty() : !busy && (i != 5 || cache)));
            g_signal_connect(control, "clicked", G_CALLBACK(+[](GtkButton *w, gpointer data) {
                gtk_dialog_response(GTK_DIALOG(gtk_widget_get_toplevel(GTK_WIDGET(w))), GPOINTER_TO_INT(data));
            }), GINT_TO_POINTER(i + 1));
            gtk_container_add(GTK_CONTAINER(row), control);
        }
        if (busy) label(body, notice, "hint");
        if (!feedback.empty()) label(body, feedback, "total");
        gtk_widget_show_all(dialog);
        int action = gtk_dialog_run(GTK_DIALOG(dialog));
        gtk_widget_destroy(dialog);
        return action;
    }

    void open() const {
        auto &entry = entries[index];
        auto &db = *entry.library;
        const auto &app = *entry.installed;
        string feedback;
        while (true) {
            try {
                auto data = db.record(app, 1).value_or("");
                auto cache = db.record(app, 2).value_or("").size();
                string folder = db.folder(app);
                int action = panel(app, folder, feedback, db.custom(), data, cache);
                if (action <= 0) return;
                feedback.clear();
                if (busy && action != 1 && action != 4) return;
                if (action == 1) reveal(folder);
                if (action == 2 || action == 3) {
                    string parent = action == 2 ? choose(GTK_FILE_CHOOSER_ACTION_SELECT_FOLDER, "Choose a parent folder") : "";
                    if (action == 2 && parent.empty()) continue;
                    string target = db.destination(app, parent);
                    if (confirm("Move data", app.title + "\n\nFrom\n" + folder + "\n\nTo\n" + target +
                        "\n\nMove the active save and cache. Keep the drive connected. The package, recovery copy and permissions stay in this profile.")) {
                        feedback = db.relocate(app, target) ? "Data moved." : "Data moved. The old folder contains other files.";
                    }
                } else if (action == 4) {
                    auto path = choose(GTK_FILE_CHOOSER_ACTION_SAVE, "Export a copy of the save",
                                       app.id + (app.schema.empty() ? "-save.txt" : "-save.json"));
                    if (!path.empty()) { db.export_save(app, path); feedback = "Save exported."; }
                } else if (action == 5) {
                    auto path = choose(GTK_FILE_CHOOSER_ACTION_OPEN, "Choose a JSON save");
                    if (path.empty()) continue;
                    auto imported = read_file(path, 65536);
                    validate_save(app, imported);
                    if (confirm("Import save", app.title + "\n" + path + "\n\nReplace the current save with this file?")) {
                        db.import_save(app, imported);
                        feedback = "Save imported. Open the app to load it.";
                    }
                } else if (action == 6 && confirm("Clear cache", app.title + "\nYour saved data will stay in place.")) {
                    db.clear_cache(app);
                    feedback = "Cache cleared.";
                }
            } catch (const std::exception &e) { message(e.what()); return; }
        }
    }
};
