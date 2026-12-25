// Included inside the desktop namespace. Only native controls can change packages.
static std::unique_ptr<Library> library;
static std::shared_ptr<Package> installed;
static bool signed_tab[6];
struct Ticket { string nonce, input; };
static Ticket tickets[6];
static GtkWidget *review_dialog;
static string library_error;

static void message(const string &reason) {
    auto *dialog = gtk_message_dialog_new(GTK_WINDOW(window), GTK_DIALOG_MODAL, GTK_MESSAGE_ERROR,
                                         GTK_BUTTONS_CLOSE, "%s", reason.c_str());
    gtk_dialog_run(GTK_DIALOG(dialog));
    gtk_widget_destroy(dialog);
}

static void refresh() {
    auto app = library->load();
    installed = app ? std::make_shared<Package>(std::move(*app)) : nullptr;
    Byte state = installed ? 1 : 0;
    if (installed) {
        try { if (library->load(2)) state = 2; }
        catch (const std::exception &) { state = 2; } // Review reports the damaged copy.
    }
    if (!dispatch(Sync, state)) g_error("Unexpected package change.");
}

static void open_library() {
    try {
        const char *location = g_getenv("STRATA_NATIVE_PROFILE");
        const char *pub = g_getenv("STRATA_NATIVE_KEY");
        string root = location ? location : string(g_get_user_data_dir()) + "/strata-native-v1";
        if (!pub) throw std::runtime_error("Configure a trusted SDK publisher before installing.");
        string key = read_file(pub, 32);
        library = std::make_unique<Library>(root, key);
        refresh();
    } catch (const std::exception &e) {
        library_error = e.what();
        library.reset();
    }
}

static bool current() {
    if (!installed || !library) return false;
    try {
        auto checked = library->load();
        return checked && checked->raw == installed->raw;
    } catch (const std::exception &) { return false; }
}

static string choose_package() {
    auto *dialog = gtk_file_chooser_dialog_new("Choose a trusted SDK v1 package", GTK_WINDOW(window),
        GTK_FILE_CHOOSER_ACTION_OPEN, "Cancel", GTK_RESPONSE_CANCEL, "Review", GTK_RESPONSE_ACCEPT, nullptr);
    auto chooser = GTK_FILE_CHOOSER(dialog);
    auto *filter = gtk_file_filter_new();
    gtk_file_filter_add_pattern(filter, "*.strata");
    gtk_file_chooser_set_filter(chooser, filter);
    if (auto *suggestion = g_getenv(installed ? "STRATA_NATIVE_UPDATE" : "STRATA_NATIVE_FIRST")) {
        gchar *file = g_canonicalize_filename(suggestion, nullptr);
        gtk_file_chooser_set_filename(chooser, file);
        g_free(file);
    }
    string path;
    if (gtk_dialog_run(GTK_DIALOG(dialog)) == GTK_RESPONSE_ACCEPT) {
        gchar *file = gtk_file_chooser_get_filename(chooser);
        if (file) path = file;
        g_free(file);
    }
    gtk_widget_destroy(dialog);
    return path;
}

struct ReviewText { bool restore; string action, detail, warning; };
static bool review(const Package &app, const ReviewText &text) {
    auto &action = text.action;
    string heading = action + " " + app.caption() + "?";
    string note = app.id + "  /  Linux x86-64  /  Native CPU\nEd25519 publisher SHA-256\n" +
                  app.publisher.substr(0, 32) + "\n" + app.publisher.substr(32) + "\n\n";
    if (installed) note += "Current version: " + installed->caption() + "\n";
    note += text.detail + "\n" + text.warning;
    review_dialog = gtk_message_dialog_new(GTK_WINDOW(window), GTK_DIALOG_MODAL, GTK_MESSAGE_QUESTION,
                                          GTK_BUTTONS_CANCEL, "%s", heading.c_str());
    gtk_message_dialog_format_secondary_text(GTK_MESSAGE_DIALOG(review_dialog), "%s", note.c_str());
    gtk_widget_set_name(review_dialog, "consent");
    auto *accept = gtk_dialog_add_button(GTK_DIALOG(review_dialog), action.c_str(), GTK_RESPONSE_ACCEPT);
    gtk_widget_set_name(accept, "install");
    gtk_dialog_set_default_response(GTK_DIALOG(review_dialog), GTK_RESPONSE_CANCEL);
    bool accepted = gtk_dialog_run(GTK_DIALOG(review_dialog)) == GTK_RESPONSE_ACCEPT;
    gtk_widget_destroy(review_dialog);
    review_dialog = nullptr;
    return accepted;
}

static void manage(const ReviewText &text) {
    bool restore = text.restore;
    try {
        if (!library) throw std::runtime_error(library_error);
        for (bool open : signed_tab) if (open) throw std::runtime_error("Close all app tabs first.");
        string path = restore ? "" : choose_package();
        if (!restore && path.empty()) return;
        auto candidate = restore ? library->load(2) : std::optional<Package>(library->inspect(path));
        if (!candidate) throw std::runtime_error("Missing recovery copy.");
        if (review(*candidate, text)) {
            library->replace(*candidate, restore);
            refresh();
        }
    } catch (const std::exception &e) { message(e.what()); }
}

static void reply(Byte id, const Json::Value &value) {
    Json::StreamWriterBuilder builder;
    builder["indentation"] = "";
    send(id, Json::writeString(builder, value));
}

static void sdk_error(Byte id, const string &reason) {
    Json::Value response;
    response["action"]["error"] = reason;
    reply(id, response);
}

static void issue(Byte id) {
    gchar *token = g_uuid_string_random();
    tickets[id] = {token, request};
    g_free(token);
    Json::Value response;
    response["action"]["ticket"] = tickets[id].nonce;
    response["action"]["modes"].append(installed->mode);
    reply(id, response);
}

static void deliver(Byte id) {
    Json::Value response;
    response["state"] = result.code ? "failed" : "done";
    if (!result.code) {
        gchar *data = g_base64_encode(reinterpret_cast<const guchar *>(result.data.data()), result.data.size());
        response["data"] = data;
        g_free(data);
    } else response["error"] = "Native job failed or sandbox unavailable.";
    reply(id, response);
}

static void storage(Byte id, const Json::Value &msg) {
    Json::Value response;
    auto &r = response["storage"];
    if (!msg["id"].isInt() || msg["id"].asInt() <= 0) return;
    r["id"] = msg["id"];
    try {
        int slot = msg["slot"] == "data" ? 1 : msg["slot"] == "cache" ? 2 : 0;
        if (msg["op"] == "get") {
            auto record = library->record(*installed, slot);
            if (record) r["value"] = *record;
            else r["value"] = Json::Value();
        } else if (msg["op"] == "put" && msg["value"].isString()) {
            string text = msg["value"].asString();
            library->record(*installed, slot, &text);
            r["value"] = Json::UInt(text.size());
        } else throw std::runtime_error("Invalid record request.");
    } catch (const std::exception &e) { r["error"] = e.what(); }
    reply(id, response);
}

static void receive(Byte id, const string &payload) {
    Json::CharReaderBuilder builder;
    builder["rejectDupKeys"] = builder["failIfExtra"] = true;
    builder["stackLimit"] = 12;
    std::unique_ptr<Json::CharReader> parser(builder.newCharReader());
    Json::Value msg;
    string errors;
    try {
        if (!parser->parse(payload.data(), payload.data() + payload.size(), &msg, &errors) || !msg.isObject())
            throw std::runtime_error("Invalid message.");
        const auto &type = msg["type"];
        if (type == "ready") {
            Json::Value info;
            info["restore"] = Json::Value();
            info["actionAPI"] = info["storageAPI"] = 1;
            info["version"] = installed->version;
            reply(id, info);
        } else if (type == "storage") storage(id, msg);
        else if (pending) sdk_error(id, "A CPU permission request is pending.");
        else if (type == "finish") {
            if (!tickets[id].nonce.empty() && msg["ticket"] == tickets[id].nonce) {
                dispatch(Release, id);
                tickets[id] = {};
            }
        } else if (type == "authorize") {
            if (!msg["modes"].isArray() || msg["modes"].size() != 1 ||
                msg["modes"][0] != installed->mode || !msg["input"].isString() || !current())
                throw std::runtime_error("Invalid native request.");
            string input = msg["input"].asString();
            if (input.empty() || input.size() > 1024 || !g_utf8_validate(input.data(), input.size(), nullptr))
                throw std::runtime_error("Invalid input.");
            request = input;
            if (!dispatch(Submit, id)) sdk_error(id, "Inactive tab.");
            if (!pending) request.clear();
        } else if (type == "run") {
            auto ticket = std::move(tickets[id]);
            tickets[id] = {};
            if (ticket.nonce.empty() || msg["ticket"] != ticket.nonce || msg["input"] != ticket.input ||
                msg["mode"] != installed->mode || !current()) {
                dispatch(Release, id);
                throw std::runtime_error("Invalid or expired native action.");
            }
            request = ticket.input;
            if (!dispatch(Redeem, id)) sdk_error(id, "CPU access expired.");
            request.clear();
        }
    } catch (const std::exception &) { sdk_error(id, "Invalid or expired SDK request."); }
}
