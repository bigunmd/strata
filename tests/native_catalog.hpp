// Signed fixtures share an ephemeral publisher. No private key leaves this process.
#include <openssl/evp.h>
#include <zip.h>

static void seed_catalog(const string &path) {
    auto *key = EVP_PKEY_Q_keygen(nullptr, nullptr, "ED25519");
    string pub(32, 0);
    size_t length = pub.size();
    g_assert(key && EVP_PKEY_get_raw_public_key(key, (unsigned char *)pub.data(), &length) == 1);
    std::ofstream(path + "/publisher.pub") << pub;
    auto source = verify(read_file(first), read_file("build/ui/demo.pub"));
    auto &binary = source.modes.begin()->second.executable;
    for (int i = 1; i <= 9; ++i) {
        string number = std::to_string(i), id = "sample-" + number;
        string manifest = "id = '" + id + "'\ntitle = 'Sample " + number +
            "'\nversion = '1.0.0'\nprotocol = 2\nactions = 1\nresources = []\n"
            "[modes.square]\nrequires = 'cpu'\nvariants.linux-x86_64 = 'square'\n";
        string html = "<h1>Sample " + number + "</h1>";
        string file = path + "/fixture.zip";
        auto *zip = zip_open(file.c_str(), ZIP_CREATE | ZIP_EXCL, nullptr);
        g_assert(zip);
        auto add = [&](const char *name, const string &data) {
            auto *item = zip_source_buffer(zip, data.data(), data.size(), 0);
            auto idx = zip_file_add(zip, name, item, 0);
            g_assert(idx >= 0 && !zip_set_file_compression(zip, idx, ZIP_CM_STORE, 0));
        };
        add("app.toml", manifest);
        add("index.html", html);
        add("bin/linux-x86_64/square", binary);
        g_assert(!zip_close(zip));
        string header("STRATA\0\1", 8), body = read_file(file), message = header + body, signature(64, 0);
        g_assert(!unlink(file.c_str()));
        auto *ctx = EVP_MD_CTX_new();
        length = signature.size();
        g_assert(EVP_DigestSignInit(ctx, nullptr, nullptr, nullptr, key) == 1);
        g_assert(EVP_DigestSign(ctx, (unsigned char *)signature.data(), &length,
                                (const unsigned char *)message.data(), message.size()) == 1);
        EVP_MD_CTX_free(ctx);
        auto app = verify(header + signature + body, pub);
        if (i == 9) {
            std::ofstream(path + "/selected.strata") << app.raw;
        } else {
            Library db(i == 1 ? path : path + "/app-1-" + id, pub);
            db.replace(app);
        }
    }
    EVP_PKEY_free(key);
    g_setenv("STRATA_NATIVE_KEY", (path + "/publisher.pub").c_str(), TRUE);
    g_setenv("STRATA_NATIVE_FIRST", (path + "/selected.strata").c_str(), TRUE);
}

static void remove_choice(int choice) {
    g_timeout_add(180, +[](gpointer data) -> gboolean {
        int option = GPOINTER_TO_INT(data);
        if (delete_save) {
            g_assert(!gtk_toggle_button_get_active(GTK_TOGGLE_BUTTON(delete_save)));
            snapshot(review_dialog, "remove-app");
            if (option > 1) gtk_toggle_button_set_active(GTK_TOGGLE_BUTTON(delete_save), TRUE);
            gtk_dialog_response(GTK_DIALOG(review_dialog), option ? GTK_RESPONSE_ACCEPT : GTK_RESPONSE_CANCEL);
            return option > 1;
        }
        auto *windows = gtk_window_list_toplevels();
        for (auto *p = windows; p; p = p->next)
            if (GTK_IS_MESSAGE_DIALOG(p->data) && gtk_widget_get_visible(GTK_WIDGET(p->data)))
                gtk_dialog_response(GTK_DIALOG(p->data), option == 3 ? GTK_RESPONSE_ACCEPT : GTK_RESPONSE_CANCEL);
        g_list_free(windows);
        return G_SOURCE_REMOVE;
    }, GINT_TO_POINTER(choice));
    gtk_button_clicked(GTK_BUTTON(widgets[69]));
}

static gboolean exercise_catalog(gpointer) {
    static int step;
    static GtkWidget *owner;
    static string saved = "retained", cache = "temporary";
    switch (step++) {
    case 0:
        g_assert(catalog.size() == 8 && cards[0] == 0);
        snapshot(window, "library-page");
        for (int i = 0; i < 5; ++i) {
            if (i == 3) gtk_button_clicked(GTK_BUTTON(widgets[73]));
            gtk_button_clicked(GTK_BUTTON(widgets[31 + (i%3)*6]));
            g_assert(signed_tab[i+1]->installed->id == "sample-" + std::to_string(i+1));
            key(GDK_KEY_t);
            g_assert(!dispatch(Remove, i%3));
        }
        owner = pages[1];
        choose(70, true);
        g_assert(page_number == 2 && catalog.size() == 9 && cards[2] == 7);
        break;
    case 1: {
        snapshot(window, "library-last");
        auto &entry = entries[cards[2]];
        auto &app = *entry.installed;
        g_assert(app.id == "sample-9" && !gtk_widget_get_sensitive(widgets[43]));
        entry.library->record(app, 1, &saved);
        entry.library->record(app, 2, &cache);
        entry.library->remember(app, 1);
        refresh(cards[2]);
        g_assert(style(59, "saved"));
        remove_choice(0);
        g_assert(entry.installed && entry.library->access(*entry.installed));
        remove_choice(1);
        g_assert(!entry.installed && cards[2] == 8 && entry.library->retained_id() == "sample-9");
        g_assert(pages[1] == owner && signed_tab[1]->installed->id == "sample-1");
        g_assert(dispatch(Select, 1) && js(1, "document.body.innerText.trim()") == "Sample 1");
        key(GDK_KEY_t);
        for (int i = 1; i <= 5; ++i) g_assert(dispatch(Close, i));
        open_library();
        choose(70, true);
        break;
    }
    case 2: {
        auto &entry = entries[cards[2]];
        auto &app = *entry.installed;
        g_assert(app.id == "sample-9" && !entry.library->access(app) && style(59, "locked"));
        g_assert(entry.library->record(app, 1) == saved && !entry.library->record(app, 2));
        remove_choice(2);
        g_assert(entry.installed && entry.library->record(app, 1) == saved);
        remove_choice(3);
        g_assert(!entry.installed && entry.library->retained_id().empty());
        choose(70, true);
        auto &fresh = entries[cards[2]];
        g_assert(!fresh.library->record(*fresh.installed, 1) && !fresh.library->access(*fresh.installed));
        fresh.library->remove(*fresh.installed, true);
        gtk_button_clicked(GTK_BUTTON(widgets[72]));
        g_assert(page_number == 1);
        gtk_button_clicked(GTK_BUTTON(widgets[72]));
        g_assert(page_number == 0 && !dispatch(Browse, 1));
        gtk_window_close(GTK_WINDOW(window));
        return G_SOURCE_REMOVE;
    }
    }
    return G_SOURCE_CONTINUE;
}
