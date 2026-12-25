// Modal review keeps the selected installation bound while GTK continues to
// deliver task progress. A cancelled transfer only owns its private buffer.
static GtkWidget *source_dialog, *source_entry;
static bool reviewing;
struct Transfer {
    string url, error;
    bool strict;
    Download result;
    GtkWidget *dialog;
};

static std::optional<Download> retrieve(string &url) {
    auto *dialog =
        gtk_dialog_new_with_buttons("Signed release", GTK_WINDOW(window), GTK_DIALOG_MODAL, "Cancel",
                                    GTK_RESPONSE_CANCEL, "Download for review", GTK_RESPONSE_ACCEPT, nullptr);
    auto *box = gtk_dialog_get_content_area(GTK_DIALOG(dialog));
    gtk_container_set_border_width(GTK_CONTAINER(box), 16);
    gtk_box_set_spacing(GTK_BOX(box), 10);
    auto *label = gtk_label_new("HTTPS package link");
    gtk_widget_set_halign(label, GTK_ALIGN_START);
    gtk_container_add(GTK_CONTAINER(box), label);
    auto *input = gtk_entry_new();
    gtk_entry_set_width_chars(GTK_ENTRY(input), 68);
    gtk_entry_set_placeholder_text(GTK_ENTRY(input), "https://example.org/app.strata");
    gtk_entry_set_text(GTK_ENTRY(input), url.c_str());
    gtk_editable_set_editable(GTK_EDITABLE(input), url.empty());
    gtk_container_add(GTK_CONTAINER(box), input);
    gtk_widget_show_all(dialog);
    source_dialog = dialog;
    source_entry = input;
    bool accepted = gtk_dialog_run(GTK_DIALOG(dialog)) == GTK_RESPONSE_ACCEPT;
    url = gtk_entry_get_text(GTK_ENTRY(input));
    gtk_widget_destroy(dialog);
    source_dialog = source_entry = nullptr;
    if (!accepted) return {};
    if (!valid_url(url)) throw std::runtime_error("Enter a direct public HTTPS link ending in .strata.");
    auto *wait = gtk_message_dialog_new(GTK_WINDOW(window), GTK_DIALOG_MODAL, GTK_MESSAGE_INFO,
                                        GTK_BUTTONS_CANCEL, "Downloading for review…");
    auto *job = new Transfer{url, {}, g_strcmp0(g_getenv("STRATA_REQUIRE_HYBRID"), "1") == 0, {}, wait};
    auto *task = g_task_new(
        nullptr, nullptr,
        [](GObject *, GAsyncResult *res, gpointer data) {
            auto *t = static_cast<Transfer *>(data);
            if (t->dialog) gtk_dialog_response(GTK_DIALOG(t->dialog), GTK_RESPONSE_OK);
            (void)res;
        },
        job);
    g_task_set_task_data(task, job, [](gpointer p) { delete static_cast<Transfer *>(p); });
    g_task_run_in_thread(task, [](GTask *task, gpointer, gpointer data, GCancellable *) {
        auto *t = static_cast<Transfer *>(data);
        try {
            t->result = download(t->url, t->strict);
        } catch (const std::exception &e) {
            t->error = e.what();
        }
        g_task_return_boolean(task, TRUE);
    });
    bool done = gtk_dialog_run(GTK_DIALOG(wait)) == GTK_RESPONSE_OK;
    job->dialog = nullptr;
    gtk_widget_destroy(wait);
    if (!done) {
        g_object_unref(task);
        return {};
    }
    auto failure = job->error;
    auto result = std::move(job->result);
    g_object_unref(task);
    if (!failure.empty()) throw std::runtime_error(failure);
    return result;
}

static std::optional<Package> local_review(const string &raw, const string &path) {
    auto *dialog =
        gtk_file_chooser_dialog_new("Unknown publisher · Select an independent public key", GTK_WINDOW(window),
                                    GTK_FILE_CHOOSER_ACTION_OPEN, "Cancel", GTK_RESPONSE_CANCEL,
                                    "Verify this file", GTK_RESPONSE_ACCEPT, nullptr);
    gtk_file_chooser_set_filename(GTK_FILE_CHOOSER(dialog), (path + ".pub").c_str());
    gchar *file = nullptr;
    if (gtk_dialog_run(GTK_DIALOG(dialog)) == GTK_RESPONSE_ACCEPT)
        file = gtk_file_chooser_get_filename(GTK_FILE_CHOOSER(dialog));
    gtk_widget_destroy(dialog);
    if (!file) return {};
    string key = file;
    g_free(file);
    auto app = verify(raw, read_file(key, 70000));
    for (auto &[pin, configured] : publishers) {
        if (configured.substr(0, 32) == app.trust.substr(0, 32))
            throw std::runtime_error("This publisher is already configured. Use its approved key history.");
        if (configured.size() > 1993) {
            for (size_t offset = 1993; offset + 1984 + 3373 <= configured.size(); offset += 1984)
                if (configured.substr(offset, 32) == app.trust.substr(0, 32))
                    throw std::runtime_error("A release key is not an independent publisher.");
        }
    }
    dialog = gtk_message_dialog_new(GTK_WINDOW(window), GTK_DIALOG_MODAL, GTK_MESSAGE_WARNING,
                                    GTK_BUTTONS_CANCEL, "Unknown publisher · %s", app.caption().c_str());
    gtk_message_dialog_format_secondary_text(
        GTK_MESSAGE_DIALOG(dialog),
        "Check this publisher fingerprint through an independent source.\n%s\n%s\n"
        "A signature alone cannot establish the publisher's identity.\nThis approval covers only the selected "
        "file.",
        app.publisher.substr(0, 32).c_str(), app.publisher.substr(32).c_str());
    auto *box = gtk_message_dialog_get_message_area(GTK_MESSAGE_DIALOG(dialog));
    auto *check = gtk_check_button_new_with_label("I trust this file and understand the risk");
    gtk_container_add(GTK_CONTAINER(box), check);
    gtk_widget_show(check);
    auto *ok = gtk_dialog_add_button(GTK_DIALOG(dialog), "Continue", GTK_RESPONSE_ACCEPT);
    g_object_bind_property(check, "active", ok, "sensitive", G_BINDING_SYNC_CREATE);
    bool approved = gtk_dialog_run(GTK_DIALOG(dialog)) == GTK_RESPONSE_ACCEPT &&
                    gtk_toggle_button_get_active(GTK_TOGGLE_BUTTON(check));
    gtk_widget_destroy(dialog);
    if (!approved) return {};
    return app;
}

static void reply(Byte id, const Json::Value &value);
static Byte sdk_sender;
static void release_request(Entry &entry, ReviewText text, Json::Value &status) {
    const auto app = entry.installed;
    auto &db = *entry.library;
    if (db.local_only())
        throw std::runtime_error("Approval covers only this file. Remove and reinstall to change versions.");
    status["status"] = "cancelled";
    std::optional<Package> next;
    bool restore = text.kind == Restore;
    if (restore)
        next = db.load(2);
    else if (text.kind == Review) {
        auto path = choose_package(entry.pin, true);
        if (path.empty()) return;
        next = db.inspect(path);
    } else {
        string url = app->channel;
        if (url.empty() && sdk_sender)
            throw std::runtime_error("No signed update channel. Use the file update button.");
        auto fetched = retrieve(url);
        if (!fetched) return;
        next = db.proposal(fetched->raw);
        text.detail = url + "\n" + fetched->transport + "\n" + text.detail;
    }
    if (!next) throw std::runtime_error("No recovery copy.");
    status["version"] = next->version;
    if (next->raw == app->raw) {
        status["status"] = "current";
        if (!sdk_sender) FilePanel::confirm("OK", "Already up to date · " + app->caption());
        return;
    }
    if (text.kind == Check) {
        status["status"] = "available";
        return;
    }
    bool rotate = next->generation > app->generation;
    bool reset = !restore && !rotate && db.reset_needed(*next);
    if (rotate) {
        text.action = "Change release keys for";
        text.detail = "Same app files. Retire the previous keys, recovery copy and permissions.\nOld signer\n" +
                      app->signer.substr(0, 32) + "\n" + app->signer.substr(32) + "\nNew signer\n" +
                      next->signer.substr(0, 32) + "\n" + next->signer.substr(32);
    } else if (reset) {
        text.action = "Update and start empty";
        text.detail = "Incompatible save. The current data will remain only in the recovery copy.";
    }
    if (sdk_sender) text.warning += "\nAll tabs of this app will close. Unsaved edits will be lost.";
    if (!review(*next, text)) return;
    if (!entry.current() || (worker && signed_tab[worker] == &entry))
        throw std::runtime_error("App busy or changed.");
    if (rotate)
        db.rotate(*next);
    else
        db.replace(*next, restore, reset);
    for (Byte id = 1; id < 6; ++id)
        if (signed_tab[id] == &entry) dispatch(Close, id);
    refresh(text.index);
    dispatch(Select, 0);
    for (size_t i = 0; i < cards.size(); ++i)
        if (cards[i] == text.index && sdk_sender) dispatch(Installed, Byte(i));
}
