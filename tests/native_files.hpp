// Exercise modal dialogs in the disposable test profile with a real signed schema.
static void file_actions(const string &path, bool accept) {
    struct Flow { string file; int stage{}; bool accept; } flow{path, 0, accept};
    auto step = +[](gpointer data) -> gboolean {
        auto &f = *static_cast<Flow *>(data);
        auto *windows = gtk_window_list_toplevels();
        GtkWidget *dialog = nullptr;
        for (auto *p = windows; p; p = p->next)
            if (GTK_IS_DIALOG(p->data) && gtk_widget_get_visible(GTK_WIDGET(p->data))) {
                dialog = GTK_WIDGET(p->data);
                break;
            }
        g_list_free(windows);
        if (!dialog) return G_SOURCE_CONTINUE;
        if (GTK_IS_FILE_CHOOSER(dialog)) {
            auto *chooser = GTK_FILE_CHOOSER(dialog);
            if (f.stage == 1) {
                gtk_file_chooser_set_filename(chooser, f.file.c_str());
                ++f.stage;
            } else {
                auto *name = gtk_file_chooser_get_filename(chooser);
                if (name && name == f.file) gtk_dialog_response(GTK_DIALOG(dialog), GTK_RESPONSE_ACCEPT);
                g_free(name);
            }
        } else if (GTK_IS_MESSAGE_DIALOG(dialog)) {
            g_assert(f.stage == 2);
            ++f.stage;
            gtk_dialog_response(GTK_DIALOG(dialog), f.accept ? GTK_RESPONSE_ACCEPT : GTK_RESPONSE_CANCEL);
        } else {
            g_assert(!strcmp(gtk_widget_get_name(dialog), "storage"));
            if (f.stage == 0) {
                snapshot(dialog, "storage");
                ++f.stage;
                gtk_dialog_response(GTK_DIALOG(dialog), 5);
            } else {
                g_assert(f.stage == 3);
                ++f.stage;
                gtk_dialog_response(GTK_DIALOG(dialog), GTK_RESPONSE_CLOSE);
                return G_SOURCE_REMOVE;
            }
        }
        return G_SOURCE_CONTINUE;
    };
    g_timeout_add(240, step, &flow);
    gtk_button_clicked(GTK_BUTTON(widgets[65]));
    g_assert(flow.stage == 4);
}

static void test_files(Entry &lab) {
    auto &app = *lab.installed;
    string root = g_getenv("STRATA_NATIVE_PROFILE");
    string path = root + "/save.json";
    auto &db = lab.library;
    string original = db->record(app, 1).value();
    auto cache = db->record(app, 2);
    g_assert(cache && !cache->empty());
    db->export_save(app, path);
    g_assert(read_file(path) == original);
    refuses([&]{ db->export_save(app, path); });
    refuses([&]{ db->relocate(app, root); });
    g_assert(db->record(app, 1) == original);
    auto *parent = g_mkdtemp(g_strdup("/dev/shm/strata-test-XXXXXX"));
    g_assert(parent);
    string target = db->destination(app, parent);
    g_assert(db->relocate(app, target) && db->custom());
    g_assert(db->record(app, 1) == original && db->record(app, 2) == cache);
    auto &other = *installed;
    g_assert(library->record(other, 1) == "23");
    string offline = target + ".away";
    g_assert(!rename(target.c_str(), offline.c_str()));
    refuses([&]{ db->record(app, 1); });
    refuses([&]{ db->record(app, 1, &original); });
    g_assert(!rename(offline.c_str(), target.c_str()));
    db.reset();
    db = std::make_unique<Library>(root + "/entry-2", read_file(setting("KEY", 1)));
    g_assert(db->folder(app) == target && db->access(app) == 2);
    string changed = R"({"version":1,"width":512,"steps":1024,"high":355,"low":145})";
    for (const string &bad : std::vector<string>{"{}", "x", string(65537,'x'), "{\"version\":1," + changed.substr(1),
            "{\"extra\":1," + changed.substr(1), "{\"version\":2," + changed.substr(13),
            changed.substr(0,changed.find("355")) + "356,\"low\":145}"}) {
        refuses([&]{ db->import_save(app, bad); });
        g_assert(db->record(app, 1) == original);
    }
    db->import_save(app, changed);
    file_actions(path, false);
    g_assert(db->record(app, 1) == changed);
    file_actions(path, true);
    g_assert(db->record(app, 1) == original && db->access(app) == 2 && !worker && !prompt);
    db->clear_cache(app);
    g_assert(!db->record(app, 2) && db->record(app, 1) == original);
    string foreign = target + "/keep.txt";
    std::ofstream(foreign) << "untouched";
    g_assert(!db->relocate(app, db->destination(app, "")));
    g_assert(!db->custom() && db->record(app, 1) == original && read_file(foreign) == "untouched");
    g_assert(!unlink(foreign.c_str()) && !rmdir(target.c_str()) && !rmdir(parent) && !unlink(path.c_str()));
    g_free(parent);
    g_print("OK: export, move to tmpfs, offline refusal, reopen, JSON checks, cancel, import, cache and return\n");
}
