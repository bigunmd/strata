static auto &installed = entries[0].installed;
static auto &library = entries[0].library;
// Real dialog responses on an isolated display. No test hooks in the host.
static const string first = "docs/apps/square-lab/square-lab-0.1.0.strata";
static const string latest = "docs/apps/square-lab/latest.strata";

template<class F> static void refuses(F fn) {
    try { fn(); } catch (const std::exception &) { return; }
    g_error("Expected refusal");
}

static void package_checks() {
    g_assert(library && !installed);
    auto old = library->inspect(first);
    auto next = library->inspect(latest);
    auto key = read_file("examples/square-lab/publisher.b64", 64);
    gsize n;
    auto *bytes = g_base64_decode(key.c_str(), &n);
    string pub(reinterpret_cast<char *>(bytes), n);
    g_free(bytes);
    g_assert(old.version == "0.1.0" && next.version == "0.2.0");
    auto corrupt = next.raw;
    corrupt.back() ^= 1;
    refuses([&] { verify(corrupt, pub); });
    refuses([&] { verify(next.raw, string(32, 0)); });
    refuses([&] { verify("unsigned", pub); });
    newer(old, next);
    auto patch = next;
    patch.numbers = {0, 10, 0};
    newer(next, patch);
    patch.numbers = {1, 0, 0};
    newer(next, patch);
    patch.numbers = {0, 1, 999999};
    refuses([&] { newer(next, patch); });
    refuses([&] { newer(next, next); });
    refuses([&] { newer(next, old); });
    next.id += "-other";
    refuses([&] { newer(old, next); });
    next.id = old.id;
    next.publisher += "x";
    refuses([&] { newer(old, next); });
    g_assert(!dispatch(Installed, 0) && !dispatch(Restore, 0));
}

// Fail the INSERT after the old version has been moved inside the transaction.
static void interrupted_write() {
    auto profile = string(g_getenv("STRATA_NATIVE_PROFILE")) + "/native.sqlite";
    auto transaction_fixture = [&](const char *sql) {
        library.reset();
        sqlite3 *db = nullptr;
        g_assert(sqlite3_open_v2(profile.c_str(), &db, SQLITE_OPEN_READWRITE, nullptr) == SQLITE_OK);
        g_assert(sqlite3_exec(db, sql, nullptr, nullptr, nullptr) == SQLITE_OK);
        g_assert(sqlite3_close(db) == SQLITE_OK);
        open_library();
    };
    transaction_fixture("CREATE TRIGGER fixture BEFORE DELETE ON consent BEGIN SELECT RAISE(ABORT,'test'); END;");
    refuses([] { library->remember(*installed, 0); });
    g_assert(library->access(*installed) == 1);
    refuses([] { library->replace(library->inspect(latest)); });
    g_assert(library->load()->version == "0.1.0" && library->access(*installed) == 1);
    transaction_fixture("DROP TRIGGER fixture;");
    transaction_fixture("CREATE TRIGGER fixture BEFORE INSERT ON app BEGIN SELECT RAISE(ABORT,'test'); END;");
    auto candidate = library->inspect(latest);
    refuses([&] { library->replace(candidate); });
    transaction_fixture("DROP TRIGGER fixture;");
    g_assert(installed->version == "0.1.0" && library->record(*installed, 1) == "23" && !library->load(2));
}

static gboolean answer(gpointer accept) {
    if (review_dialog) {
        snapshot(review_dialog, "sdk-review");
        gtk_dialog_response(GTK_DIALOG(review_dialog), accept ? GTK_RESPONSE_ACCEPT : GTK_RESPONSE_CANCEL);
        return G_SOURCE_REMOVE;
    }
    auto *windows = gtk_window_list_toplevels();
    for (GList *p = windows; p; p = p->next) {
        if (GTK_IS_FILE_CHOOSER_DIALOG(p->data) && gtk_widget_get_visible(GTK_WIDGET(p->data))) {
            auto *path = gtk_file_chooser_get_filename(GTK_FILE_CHOOSER(p->data));
            if (path) {
                g_assert(string(path).ends_with(installed ? latest : first) || string(path) == setting("FIRST", 0) || string(path)==setting("UPDATE",0) ||
                         (setting("FIRST", 1) && string(path).ends_with(setting("FIRST", 1))));
                gtk_dialog_response(GTK_DIALOG(p->data), GTK_RESPONSE_ACCEPT);
            }
            g_free(path);
        }
    }
    g_list_free(windows);
    return G_SOURCE_CONTINUE;
}

static void choose(int widget_id, bool accept) {
    g_timeout_add(150, answer, GUINT_TO_POINTER(accept));
    gtk_button_clicked(GTK_BUTTON(widgets[widget_id]));
}

static gboolean sdk_exercise(gpointer) {
    static int step;
    // Nested GTK dialog loops can run other timers, but this source is non-recursive.
    switch (step) {
    case 0:
        package_checks();
        choose(70, true);
        break;
    case 1:
        g_assert(installed && installed->version == "0.1.0");
        snapshot(window, "sdk-library");
        gtk_button_clicked(GTK_BUTTON(widgets[31]));
        g_assert(!dispatch(Review, 0));
        break;
    case 2:
        if (webkit_web_view_is_loading(WEBKIT_WEB_VIEW(pages[1])) || js(1, "cpu.disabled") == "true")
            return G_SOURCE_CONTINUE;
        js(1, "field.value='23';element('save').click();web.click()");
        break;
    case 3:
        g_assert(js(1, "saved.textContent") == "Saved 23");
        g_assert(js(1, "result.value") == "529");
        js(1, "cpu.click()");
        break;
    case 4:
        if (!prompt) return G_SOURCE_CONTINUE;
        gtk_dialog_response(GTK_DIALOG(prompt), Remember);
        break;
    case 5: {
        if (worker || js(1, "cpu.disabled") == "true") return G_SOURCE_CONTINUE;
        g_print("Signed SDK: %s = %s\n", js(1, "statusLine.textContent").c_str(), js(1, "result.value").c_str());
        g_assert(js(1, "result.value") == "529" && js(1, "statusLine.textContent") == "Native CPU · Rattle");
        g_assert(!dispatch(Redeem, 1));
        g_assert(style(3, "saved") && library->access(*installed) == 1);
        auto other = *installed;
        other.raw.back() ^= 1;
        g_assert(!library->access(other));
        other = *installed;
        other.publisher += "x";
        g_assert(!library->access(other));
        other = *installed;
        other.id += "-other";
        g_assert(!library->access(other));
        refuses([] { library->remember(*installed, 2); });
        string oversized(65537, 'x'), cache(262144, 'z');
        refuses([&] { library->record(*installed, 1, &oversized); });
        library->record(*installed, 2, &cache);
        cache += "x";
        refuses([&] { library->record(*installed, 2, &cache); });
        g_assert(library->record(*installed, 1) == "23");
        g_assert(dispatch(Close, 1));
        choose(32, false);
        break;
    }
    case 6:
        g_assert(installed->version == "0.1.0" && !library->load(2));
        g_assert(library->access(*installed) == 1);
        interrupted_write();
        g_assert(library->access(*installed) == 1);
        choose(32, true);
        break;
    case 7:
        g_assert(installed->version == "0.2.0" && library->load(2)->version == "0.1.0");
        g_assert(!library->access(*installed) && style(55, "locked"));
        g_assert(!library->record(*installed, 2));
        refuses([] { library->inspect(first); });
        refuses([] { library->inspect(latest); });
        library.reset();
        open_library();
        g_assert(installed->version == "0.2.0");
        gtk_button_clicked(GTK_BUTTON(widgets[31]));
        break;
    case 8:
        if (webkit_web_view_is_loading(WEBKIT_WEB_VIEW(pages[1])) || js(1, "saved.textContent") == "")
            return G_SOURCE_CONTINUE;
        g_assert(js(1, "saved.textContent") == "Restored 23");
        js(1, "element('example').click();element('save').click();cpu.click()");
        break;
    case 9:
        if (!prompt) return G_SOURCE_CONTINUE;
        gtk_dialog_response(GTK_DIALOG(prompt), Once);
        break;
    case 10:
        if (worker || js(1, "cpu.disabled") == "true") return G_SOURCE_CONTINUE;
        g_assert(js(1, "saved.textContent") == "Saved 42" && js(1, "result.value") == "1764");
        snapshot(window, "sdk-result");
        g_assert(dispatch(Close, 1));
        choose(33, true);
        break;
    case 11:
        g_assert(!library->access(*installed) && style(55, "locked"));
        g_assert(installed->version == "0.1.0" && library->record(*installed, 1) == "23");
        choose(33, true);
        break;
    case 12:
        g_assert(installed->version == "0.2.0" && library->record(*installed, 1) == "42");
        g_print("OK: real signed install, native CPU, storage quotas, update and recovery\n");
        break;
    case 13:
        snapshot(window, "sdk-update");
        gtk_button_clicked(GTK_BUTTON(widgets[31]));
        break;
    case 14:
        if (webkit_web_view_is_loading(WEBKIT_WEB_VIEW(pages[1])) || js(1, "saved.textContent") != "Restored 42")
            return G_SOURCE_CONTINUE;
        js(1, "cpu.click()");
        break;
    case 15:
        if (!prompt) return G_SOURCE_CONTINUE;
        gtk_dialog_response(GTK_DIALOG(prompt), Remember);
        break;
    case 16:
        if (worker || js(1, "cpu.disabled") == "true") return G_SOURCE_CONTINUE;
        g_assert(style(3, "saved") && library->access(*installed) == 1);
        gtk_window_close(GTK_WINDOW(window));
        return G_SOURCE_REMOVE;
    }
    ++step;
    return G_SOURCE_CONTINUE;
}
