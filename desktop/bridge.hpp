// Included inside the desktop namespace. Only native controls can change packages.
struct Entry {
    std::unique_ptr<Library> library;
    std::shared_ptr<Package> installed;
    string error;
    bool current() const {
        if (!installed || !library) return false;
        try {
            auto checked = library->load();
            return checked && checked->raw == installed->raw;
        } catch (const std::exception &) { return false; }
    }
};
static Entry entries[3];
static Entry *signed_tab[6];
struct Ticket {
    string nonce, input;
    std::vector<string> modes;
};
static Ticket tickets[6];
static std::vector<string> requested;
static string selected;
static GtkWidget *review_dialog;

static void message(const string &reason) {
    auto *dialog = gtk_message_dialog_new(GTK_WINDOW(window), GTK_DIALOG_MODAL, GTK_MESSAGE_ERROR,
                                         GTK_BUTTONS_CLOSE, "%s", reason.c_str());
    gtk_dialog_run(GTK_DIALOG(dialog));
    gtk_widget_destroy(dialog);
}

static void refresh(Byte index) {
    auto &entry = entries[index];
    auto app = entry.library->load();
    entry.installed = app ? std::make_shared<Package>(std::move(*app)) : nullptr;
    Byte state = entry.installed ? 2 : 1;
    if (entry.installed) {
        try { if (entry.library->load(2)) state = 3; }
        catch (const std::exception &) { state = 3; }
    }
    if (!dispatch(Sync, index * 4 + state)) g_error("Unexpected package change.");
}

static const char *setting(const char *name, Byte index) {
    string key = "STRATA_NATIVE_" + string(name);
    if (index) key += "_" + std::to_string(index + 1);
    return g_getenv(key.c_str());
}

static void open_library() {
    const char *location = g_getenv("STRATA_NATIVE_PROFILE");
    string root = location ? location : string(g_get_user_data_dir()) + "/strata-native-v1";
    for (Byte i = 0; i < G_N_ELEMENTS(entries); ++i) {
        auto pub = setting("KEY", i);
        if (!pub && i) continue;
        auto &entry = entries[i];
        try {
            if (!pub) throw std::runtime_error("Configure a trusted publisher before installing.");
            string profile = i ? root + "/entry-" + std::to_string(i + 1) : root;
            entry.library = std::make_unique<Library>(profile, read_file(pub, 70000));
            refresh(i);
        } catch (const std::exception &e) {
            entry.error = e.what();
            entry.installed.reset();
            entry.library.reset();
            dispatch(Sync, i * 4 + 1);
        }
    }
}

static string choose_package(Byte index) {
    auto *dialog = gtk_file_chooser_dialog_new("Choose a trusted package", GTK_WINDOW(window),
        GTK_FILE_CHOOSER_ACTION_OPEN, "Cancel", GTK_RESPONSE_CANCEL, "Review", GTK_RESPONSE_ACCEPT, nullptr);
    auto chooser = GTK_FILE_CHOOSER(dialog);
    auto *filter = gtk_file_filter_new();
    gtk_file_filter_add_pattern(filter, "*.strata");
    gtk_file_chooser_set_filter(chooser, filter);
    if (auto *suggestion = setting(entries[index].installed ? "UPDATE" : "FIRST", index)) {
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

struct ReviewText { bool restore; Byte index; string action, detail, warning; };
static bool review(const Package &app, const ReviewText &text) {
    auto &action = text.action;
    auto &installed = entries[text.index].installed;
    string heading = action + " " + app.caption() + "?";
    string access = app.capabilities == 3 ? "CPU + GPU" : app.capabilities == 2 ? "GPU" : "CPU";
    string signing = app.generation ? "Ed25519 + ML-DSA-65, generation " + std::to_string(app.generation) : "Ed25519";
    string note = app.id + "  /  Linux x86-64  /  " + access + "\n" + signing + "\nPublisher SHA-256\n" +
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
    auto &entry = entries[text.index];
    auto &library = entry.library;
    bool restore = text.restore;
    try {
        if (!library) throw std::runtime_error(entry.error);
        for (auto *open : signed_tab) if (open == &entry) throw std::runtime_error("Close all app tabs first.");
        string path = restore ? "" : choose_package(text.index);
        if (!restore && path.empty()) return;
        auto candidate = restore ? library->load(2) : std::optional<Package>(library->inspect(path));
        if (!candidate) throw std::runtime_error("Missing recovery copy.");
        for (auto &other : entries)
            if (&other != &entry && other.installed && other.installed->id == candidate->id)
                throw std::runtime_error("That app ID is already installed.");
        if (review(*candidate, text)) {
            library->replace(*candidate, restore);
            refresh(text.index);
        }
    } catch (const std::exception &e) { message(e.what()); }
}

static void reply(Byte id, const Json::Value &value) {
    Json::StreamWriterBuilder builder;
    builder["indentation"] = "";
    send(id, Json::writeString(builder, value));
}

static void notify_access(Byte id) {
    Json::Value info;
    info["permissions"]["cpu"] = bool(displayed_grants[id] & 1);
    info["permissions"]["gpu"] = bool(displayed_grants[id] & 2);
    reply(id, info);
}

static void sdk_error(Byte id, const string &reason) {
    Json::Value response;
    response["action"]["error"] = reason;
    reply(id, response);
}

static void issue(Byte id, Byte allowed) {
    auto &ticket = tickets[id];
    ticket = {};
    Json::Value response;
    auto &action = response["action"];
    action["modes"] = Json::Value(Json::arrayValue);
    if (allowed) {
        gchar *token = g_uuid_string_random();
        ticket.nonce = token;
        g_free(token);
        ticket.input = request;
        action["ticket"] = ticket.nonce;
        for (const string &mode : requested) {
            if (!(signed_tab[id]->installed->modes.at(mode).capability & allowed)) continue;
            ticket.modes.push_back(mode);
            action["modes"].append(mode);
        }
    }
    reply(id, response);
}

static void stopped(Byte id) {
    tickets[id] = {};
    Json::Value response;
    response["state"] = "cancelled";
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
    auto &library = signed_tab[id]->library;
    auto &installed = signed_tab[id]->installed;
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
    auto &installed = signed_tab[id]->installed;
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
            if (displayed_grants[id]) notify_access(id);
        } else if (type == "storage") storage(id, msg);
        else if (pending) sdk_error(id, "A native permission request is pending.");
        else if (type == "finish") {
            if (!tickets[id].nonce.empty() && msg["ticket"] == tickets[id].nonce) {
                dispatch(Release, id);
                tickets[id] = {};
            }
        } else if (type == "authorize") {
            if (!msg["modes"].isArray() || msg["modes"].empty() || msg["modes"].size() > 8 ||
                !msg["input"].isString() || !signed_tab[id]->current())
                throw std::runtime_error("Invalid native request.");
            requested.clear();
            Byte mask = 0;
            for (const auto &mode : msg["modes"]) {
                if (!mode.isString() || !installed->modes.contains(mode.asString()) ||
                    std::find(requested.begin(), requested.end(), mode.asString()) != requested.end())
                    throw std::runtime_error("Invalid mode.");
                requested.push_back(mode.asString());
                mask |= installed->modes.at(requested.back()).capability;
            }
            string input = msg["input"].asString();
            if (input.empty() || input.size() > 1024 || !g_utf8_validate(input.data(), input.size(), nullptr))
                throw std::runtime_error("Invalid input.");
            request = input;
            if (!dispatch(Submit, id + 8 * mask)) sdk_error(id, "Inactive tab.");
            if (!pending) request.clear();
        } else if (type == "run") {
            auto &ticket = tickets[id];
            if (ticket.nonce.empty() || msg["ticket"] != ticket.nonce || msg["input"] != ticket.input ||
                ticket.modes.empty() || msg["mode"] != ticket.modes.front() || !signed_tab[id]->current()) {
                dispatch(Release, id);
                stopped(id);
                return;
            }
            selected = ticket.modes.front();
            ticket.modes.erase(ticket.modes.begin());
            request = ticket.input;
            Byte device = installed->modes.at(selected).capability;
            bool more = !ticket.modes.empty();
            if (!more) ticket = {};
            if (!dispatch(Redeem, id + 8 * device + (more ? 32 : 0))) {
                dispatch(Release, id);
                stopped(id);
            }
            request.clear();
        }
    } catch (const std::exception &) { sdk_error(id, "Invalid or expired SDK request."); }
}
