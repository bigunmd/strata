// The optional loopback demo owns the other ends of two anonymous pipes.
// The only requests are single bytes. All file and URL settings come from startup.
static bool open_named(const string &id) {
    size_t offset = 0;
    for (auto &item : catalog)
        if (item.installed) {
            if (item.id == id) {
                if (!dispatch(Select, 0)) return false;
                if (page_number != offset / 3) render_page(offset / 3);
                return dispatch(Installed, offset % 3);
            }
            ++offset;
        }
    return false;
}

static std::optional<Package> demo_release;
static void announce(const char *state) {
    if (!demo_release) return;
    bool present = std::any_of(catalog.begin(), catalog.end(),
                               [](auto &i) { return i.installed && i.id == demo_release->id; });
    g_print("%s %s\n", present ? "open" : "install", state);
    fflush(stdout);
}

static gboolean demo_command(gint fd, GIOCondition, gpointer) {
    char action;
    if (read(fd, &action, 1) != 1 || action == 'Q') {
        gtk_window_close(GTK_WINDOW(window));
        return G_SOURCE_REMOVE;
    }
    if (reviewing || pending || gtk_grab_get_current() || closing) {
        announce("busy");
        return G_SOURCE_CONTINUE;
    }
    gtk_window_present(GTK_WINDOW(window));
    if (action == 'O') {
        announce(open_named(demo_release->id) ? "opened" : "failed");
        return G_SOURCE_CONTINUE;
    }
    if (action != 'I') {
        announce("failed");
        return G_SOURCE_CONTINUE;
    }
    reviewing = true;
    try {
        string origin = "Local signed demo";
        string raw;
        if (auto *url = g_getenv("STRATA_DEMO_URL")) {
            origin = url;
            auto fetched = retrieve(origin);
            if (!fetched) {
                reviewing = false;
                announce("cancelled");
                return G_SOURCE_CONTINUE;
            }
            raw = std::move(fetched->raw);
            origin += "\n" + fetched->transport;
        } else
            raw = read_file(g_getenv("STRATA_DEMO_TRANSFER"));
        if (raw != demo_release->raw) throw std::runtime_error("The demo bytes changed.");
        install_file(
            {Install, 8, "Install", "Installation grants no native access.", "Only install trusted code."}, raw,
            origin);
        announce(open_named(demo_release->id) ? "opened" : "cancelled");
    } catch (const std::exception &e) {
        g_printerr("%s\n", e.what());
        announce("failed");
    }
    reviewing = false;
    return G_SOURCE_CONTINUE;
}

static void start_handoff() {
    demo_release = verify(read_file(setting("FIRST", 0)), publishers.at(0));
    if (g_getenv("STRATA_SEED_DEMO") && catalog.empty() && entries[0].library && !entries[0].library->load()) {
        entries[0].library->replace(*demo_release);
        refresh(0);
        catalog.push_back({root, demo_release->id, 0, true});
        render_page(0);
    }
    if (!g_getenv("STRATA_DEMO_URL")) gtk_widget_hide(window);
    announce("idle");
    g_unix_fd_add(STDIN_FILENO, GIOCondition(G_IO_IN | G_IO_HUP), demo_command, nullptr);
}
