// Real file chooser and key review, using only disposable test releases.
static gboolean signing_exercise(gpointer) {
    static int step;
    const string pin = g_getenv("TEST_KEY");
    const string package = g_getenv("TEST_PACKAGE");
    const string replacement = g_getenv("TEST_REPLACEMENT");
    if (step == 0) {
        g_setenv("STRATA_NATIVE_KEY", pin.c_str(), true);
        g_setenv("STRATA_NATIVE_FIRST", package.c_str(), true);
        g_setenv("STRATA_NATIVE_UPDATE", replacement.c_str(), true);
        open_library();
        choose(70, true);
        g_assert(installed && installed->generation == 1);
        library->remember(*installed, 1);
        string saved = "sample";
        library->record(*installed, 1, &saved);
    } else if (step == 1) {
        choose(32, false);
        g_assert(installed->generation == 1 && library->access(*installed) == 1);
        choose(32, true);
        g_assert(installed->generation == 2 && library->access(*installed) == 0);
        open_library();
        g_assert(installed && installed->generation == 2 && library->record(*installed, 1) == "sample");
        refuses([&] { library->inspect(package); });
        gtk_window_close(GTK_WINDOW(window));
        g_print("OK: GTK signing review, cancellation, new keys and refusal of retired keys\n");
        return G_SOURCE_REMOVE;
    }
    ++step;
    return G_SOURCE_CONTINUE;
}

static gboolean local_exercise(gpointer) {
    static int step;
    if (!step) {
        auto package = g_getenv("TEST_PACKAGE");
        g_setenv("STRATA_NATIVE_FIRST", package, true);
        auto respond = [](gpointer data) -> gboolean {
            bool approve = data != nullptr;
            auto *windows = gtk_window_list_toplevels();
            GtkWidget *dialog = nullptr;
            for (GList *w = windows; w; w = w->next)
                if (GTK_IS_DIALOG(w->data) && gtk_widget_get_visible(GTK_WIDGET(w->data)))
                    dialog = GTK_WIDGET(w->data);
            g_list_free(windows);
            if (!dialog) return G_SOURCE_CONTINUE;
            if (GTK_IS_FILE_CHOOSER(dialog)) {
                auto *path = gtk_file_chooser_get_filename(GTK_FILE_CHOOSER(dialog));
                if (path) gtk_dialog_response(GTK_DIALOG(dialog), GTK_RESPONSE_ACCEPT);
                g_free(path);
            } else if (dialog == review_dialog) {
                gtk_dialog_response(GTK_DIALOG(dialog), GTK_RESPONSE_ACCEPT);
                return G_SOURCE_REMOVE;
            } else {
                auto *ok = gtk_dialog_get_widget_for_response(GTK_DIALOG(dialog), GTK_RESPONSE_ACCEPT);
                g_assert(ok && !gtk_widget_get_sensitive(ok));
                auto *area = gtk_message_dialog_get_message_area(GTK_MESSAGE_DIALOG(dialog));
                auto *controls = gtk_container_get_children(GTK_CONTAINER(area));
                for (GList *c = controls; c; c = c->next)
                    if (GTK_IS_CHECK_BUTTON(c->data))
                        gtk_toggle_button_set_active(GTK_TOGGLE_BUTTON(c->data), approve);
                g_list_free(controls);
                g_assert(gtk_widget_get_sensitive(ok) == approve);
                gtk_dialog_response(GTK_DIALOG(dialog), approve ? GTK_RESPONSE_ACCEPT : GTK_RESPONSE_CANCEL);
                if (!approve) return G_SOURCE_REMOVE;
            }
            return G_SOURCE_CONTINUE;
        };
        for (int i = 0; i < 2; i++) {
            g_timeout_add(150, respond, GUINT_TO_POINTER(i));
            gtk_button_clicked(GTK_BUTTON(widgets[70]));
            g_assert(catalog.size() == size_t(i));
        }
        open_library();
        auto &entry = entries[cards[0]];
        g_assert(entry.library->local_only() && !entry.installed->actions);
        g_assert(dispatch(Installed, 0));
        ++step;
    } else {
        if (webkit_web_view_is_loading(WEBKIT_WEB_VIEW(pages[1]))) return G_SOURCE_CONTINUE;
        g_assert(dispatch(35, 1 + 8) && prompt);
        gtk_dialog_response(GTK_DIALOG(prompt), Session);
        g_assert(!worker && displayed_grants[1] == 1);
        g_assert(dispatch(Close, 1));
        gtk_window_close(GTK_WINDOW(window));
        g_print("OK: unknown publisher checkbox, file-only approval, reopen and legacy access\n");
        return G_SOURCE_REMOVE;
    }
    return G_SOURCE_CONTINUE;
}
