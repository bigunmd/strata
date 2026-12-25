// Explicit network test against this project's published fixtures only.
static gboolean enter_url(gpointer text) {
    if (!source_dialog) return G_SOURCE_CONTINUE;
    if (text) gtk_entry_set_text(GTK_ENTRY(source_entry), static_cast<const char *>(text));
    snapshot(source_dialog, "https-source");
    gtk_dialog_response(GTK_DIALOG(source_dialog), GTK_RESPONSE_ACCEPT);
    return G_SOURCE_REMOVE;
}
static gboolean network_exercise(gpointer) {
    static int step = 0;
    static char url[] = "https://bigunmd.github.io/strata/apps/square-lab/square-lab-0.1.0.strata";
    if (reviewing) return G_SOURCE_CONTINUE;
    switch (step) {
    case 0:
        g_timeout_add(180, enter_url, url);
        choose(76, true);
        g_assert(installed && installed->raw == read_file(first));
        gtk_button_clicked(GTK_BUTTON(widgets[31]));
        break;
    case 1:
        if (webkit_web_view_is_loading(WEBKIT_WEB_VIEW(pages[1]))) return G_SOURCE_CONTINUE;
        g_timeout_add(150, enter_url, nullptr);
        js(1, "window.statusText=''; Strata.checkForUpdates().then(r=>window.statusText=r.status); 'queued'");
        break;
    case 2:
        if (js(1, "window.statusText") != "available") return G_SOURCE_CONTINUE;
        g_timeout_add(150, enter_url, nullptr);
        g_timeout_add(180, answer, nullptr);
        js(1, "Strata.requestUpdate().then(r=>window.statusText=r.status); 'queued'");
        break;
    case 3:
        if (js(1, "window.statusText") != "cancelled") return G_SOURCE_CONTINUE;
        g_assert(installed->raw == read_file(first));
        g_timeout_add(150, enter_url, nullptr);
        g_timeout_add(180, answer, GUINT_TO_POINTER(1));
        js(1, "Strata.requestUpdate(); 'queued'");
        break;
    case 4:
        if (installed->raw != read_file(latest)) return G_SOURCE_CONTINUE;
        g_assert(library->load(2)->raw == read_file(first));
        g_print("OK: HTTPS review, SDK check, cancel, update, verified archives\n");
        gtk_window_close(GTK_WINDOW(window));
        return G_SOURCE_REMOVE;
    }
    ++step;
    return G_SOURCE_CONTINUE;
}
