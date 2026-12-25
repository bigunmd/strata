// Included inside the desktop namespace. Only native controls can change packages.
struct Entry {
    std::unique_ptr<Library> library;
    std::shared_ptr<Package> installed;
    string path;
    unsigned pin = 0;
    bool current() const {
        if (!installed || !library) return false;
        try {
            auto checked = library->load();
            return checked && checked->raw == installed->raw;
        } catch (const std::exception &) { return false; }
    }
};
static Entry entries[8];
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

static const char *setting(const char *name, unsigned index) {
    string key = "STRATA_NATIVE_" + string(name);
    if (index) key += "_" + std::to_string(index + 1);
    return g_getenv(key.c_str());
}

#include "catalog.hpp"

static string choose_package(unsigned index, bool update) {
    auto *dialog = gtk_file_chooser_dialog_new("Choose a trusted package", GTK_WINDOW(window),
        GTK_FILE_CHOOSER_ACTION_OPEN, "Cancel", GTK_RESPONSE_CANCEL, "Review", GTK_RESPONSE_ACCEPT, nullptr);
    auto chooser = GTK_FILE_CHOOSER(dialog);
    auto *filter = gtk_file_filter_new();
    gtk_file_filter_add_pattern(filter, "*.strata");
    gtk_file_chooser_set_filter(chooser, filter);
    if (auto *suggestion = setting(update ? "UPDATE" : "FIRST", index)) {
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

struct ReviewText { Byte kind; Byte index; string action, detail, warning; };
static bool review(const Package &app, const ReviewText &text) {
    auto &action = text.action;
    auto installed = (text.kind == Install || text.kind == Link) ? nullptr : entries[text.index].installed;
    string heading = action + " " + app.caption() + "?";
    string access = app.capabilities == 3 ? "CPU + GPU" : app.capabilities == 2 ? "GPU" : "CPU";
    string signing = app.generation ? "Ed25519 + ML-DSA-65, generation " + std::to_string(app.generation) : "Ed25519";
    string note = app.id + "  /  Linux x86-64  /  " + access + "\n" + signing + "\nPublisher SHA-256\n" +
                  app.publisher.substr(0, 32) + "\n" + app.publisher.substr(32) + "\n\n";
    note += std::to_string(app.raw.size()) + " bytes\n";
    if (!app.channel.empty()) note += "Updates: " + app.channel + "\n";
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

#include "files.hpp"
#include "release.hpp"

static GtkWidget *delete_save;

// An installation always starts with a verified candidate under an existing pin.
// Reuse a retained save only through its original library and verified identity.
static void announce(const char *state);
static void install_file(const ReviewText &text,string raw={},string origin={}) {
    string path;
    if (text.kind==Link) {
        auto fetched=retrieve(origin);
        if (!fetched) return;
        origin += "\n"+fetched->transport+"\n";
        raw=std::move(fetched->raw);
    } else if (raw.empty()) {
        unsigned suggestion=publishers.empty()?0:publishers.begin()->first;
        for (const auto &[pin,key] : publishers) {
            if (std::none_of(catalog.begin(),catalog.end(),[pin](const Listing &i){return i.installed && i.pin==pin;})) {
                suggestion=pin; break;
            }
        }
        path=choose_package(suggestion,false);
        if (path.empty()) return;
        raw=read_file(path);
    }
    std::optional<Package> candidate;
    unsigned pin = 0;
    for (const auto &[source, key] : publishers) {
        try {
            candidate=verify(raw,key.size()==32 ? key : transition_key(key,raw));
            pin=source;
            break;
        }
        catch (const std::exception &) { continue; }
    }
    if (!candidate && !path.empty()) {
        candidate=local_review(raw,path);
        if (!candidate) return;
        pin=local_pin;
    }
    if (!candidate) throw std::runtime_error("No configured publisher verified this package. Check the file and signing key.");
    auto &app = *candidate;
    auto found = std::find_if(catalog.begin(), catalog.end(), [&](const Listing &item){return item.id == app.id;});
    if (found != catalog.end() && found->installed)
        throw std::runtime_error("Already installed. Use the update arrow on its card.");
    bool reinstall = found != catalog.end();
    string folder = reinstall ? found->path : legacy_path(pin);
    if (pin==local_pin && !reinstall) folder=root+"/approved-"+app.id;
    if (reinstall && found->pin!=pin)
        throw std::runtime_error("This save belongs to a different publisher.");
    if (!reinstall && std::any_of(catalog.begin(), catalog.end(), [&](auto &i){return i.path == folder;}))
        folder = root + "/app-" + std::to_string(pin+1) + "-" + app.id;
    auto prompt = text;
    if (reinstall) prompt.detail = "Reuse this app's saved data. Native permissions will start off.";
    prompt.detail=origin+prompt.detail;
    if (!review(app, prompt)) return;
    {
        Entry *bound = nullptr;
        for (auto &entry : entries) if (entry.path == folder) bound = &entry;
        if (bound && in_use(*bound)) throw std::runtime_error("Close this app first.");
        auto fresh = bound ? nullptr : std::make_unique<Library>(folder, pin_key(pin));
        Library &db = bound ? *bound->library : *fresh;
        if (db.load()) throw std::runtime_error("Installation changed. Reopen the library.");
        db.check_reinstall(app);
        db.replace(app,false,false,pin==local_pin);
        if (bound) refresh(Byte(bound-entries));
    }
    if (reinstall) found->installed = true;
    else catalog.push_back({folder,app.id,pin,true});
    size_t offset = 0;
    for (const auto &item : catalog) {
        if (item.id == app.id) break;
        if (item.installed) ++offset;
    }
    render_page(offset/3);
    announce("idle");
}

static void remove_file(Entry &entry, const ReviewText &text) {
    auto &app = *entry.installed;
    auto &db = *entry.library;
    size_t bytes = db.record(app, 1).value_or("").size();
    bool backup = db.load(2).has_value();
    string title = text.action + " " + app.caption() + "?";
    review_dialog = gtk_message_dialog_new(GTK_WINDOW(window), GTK_DIALOG_MODAL, GTK_MESSAGE_QUESTION,
                                            GTK_BUTTONS_CANCEL, "%s", title.c_str());
    gtk_widget_set_name(review_dialog, "consent");
    gtk_message_dialog_format_secondary_text(GTK_MESSAGE_DIALOG(review_dialog), "%s", text.detail.c_str());
    auto *area = gtk_message_dialog_get_message_area(GTK_MESSAGE_DIALOG(review_dialog));
    string option = text.warning + " (" + std::to_string(bytes) + " B)";
    delete_save = gtk_check_button_new_with_label(option.c_str());
    gtk_box_pack_start(GTK_BOX(area), delete_save, FALSE, FALSE, 0);
    gtk_widget_show(delete_save);
    gtk_dialog_add_button(GTK_DIALOG(review_dialog), text.action.c_str(), GTK_RESPONSE_ACCEPT);
    gtk_dialog_set_default_response(GTK_DIALOG(review_dialog), GTK_RESPONSE_CANCEL);
    bool accepted = gtk_dialog_run(GTK_DIALOG(review_dialog)) == GTK_RESPONSE_ACCEPT;
    bool erase = gtk_toggle_button_get_active(GTK_TOGGLE_BUTTON(delete_save));
    gtk_widget_destroy(review_dialog);
    review_dialog = delete_save = nullptr;
    if (!accepted) return;
    if ((erase || backup) && !FilePanel::confirm(erase ? "Delete data and remove" : "Delete recovery copy and remove",
           app.title + (erase ? "\nPermanently delete the current save and any recovery copy?" :
                                 "\nPermanently delete the previous version and its save? The current save stays."))) return;
    auto item = std::find_if(catalog.begin(), catalog.end(), [&](const auto &i){return i.path == entry.path;});
    if (item == catalog.end() || in_use(entry)) throw std::runtime_error("App in use. Try again.");
    db.remove(app, erase);
    if (erase && db.retained_id().empty()) catalog.erase(item);
    else item->installed = false;
    refresh(Byte(&entry-entries));
    render_page(page_number);
    announce("idle");
}

static void manage(const ReviewText &text) {
    if (reviewing) return;
    reviewing=true;
    struct End { ~End(){ reviewing=false; } } end;
    Json::Value response;
    auto sender=sdk_sender;
    auto *original=sender ? pages[sender] : nullptr;
    if (original) g_object_ref(original);
    try {
        if (text.kind == Install || text.kind == Link) { install_file(text); return; }
        auto &entry=entries[text.index];
        if (!entry.current() || (!sender && in_use(entry))) throw std::runtime_error("Close all app tabs and check the installation.");
        if (text.kind==Remove) { remove_file(entry,text); return; }
        release_request(entry,text,response["update"]);
    } catch (const std::exception &e) {
        if (sender) response["update"]["error"]=e.what();
        else message(e.what());
    }
    if (original) {
        if (pages[sender]==original) reply(sender,response);
        g_object_unref(original);
    }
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

static Byte legacy_run;
static void issue(Byte id, Byte allowed) {
    if (!signed_tab[id]->installed->actions) {
        if (allowed) legacy_run=id;
        else {Json::Value error; error["error"]="Permission denied."; reply(id,error);}
        return;
    }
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
            if (!installed->channel.empty() && !signed_tab[id]->library->local_only()) info["updateAPI"]=1;
            info["version"] = installed->version;
            reply(id, info);
            if (displayed_grants[id]) notify_access(id);
        } else if (type == "storage") storage(id, msg);
        else if (type=="updates") {
            if (!reviewing && !pending && !sdk_sender && msg.size()==2 &&
                (msg["action"]=="check" || msg["action"]=="review") && !installed->channel.empty()) {
                sdk_sender=id;
                bool ok=dispatch(msg["action"]=="check" ? Check : Upgrade,id);
                sdk_sender=0;
                if (ok) return;
            }
            Json::Value response;
            response["update"]["error"]="Select this app and finish other tasks first.";
            reply(id,response);
        } else if (reviewing) sdk_error(id,"Finish the package review first.");
        else if (pending) sdk_error(id, "A native permission request is pending.");
        else if (type == "finish") {
            if (!tickets[id].nonce.empty() && msg["ticket"] == tickets[id].nonce) {
                dispatch(Release, id);
                tickets[id] = {};
            }
        } else if (!installed->actions && type=="run") {
            if (!msg["mode"].isString() || !msg["input"].isString() || !installed->modes.contains(msg["mode"].asString()))
                throw std::runtime_error("Invalid legacy request.");
            auto name=msg["mode"].asString();
            auto mask=installed->modes.at(name).capability;
            auto input=msg["input"].asString();
            if (!(displayed_grants[id]&mask) || input.empty() || input.size()>1024 || !signed_tab[id]->current()) {
                Json::Value error; error["error"]="Check input and native permission."; reply(id,error); return;
            }
            selected=name;
            request=input;
            if (!dispatch(Submit,id+8*mask)) stopped(id);
            request.clear();
        } else if (installed->actions && type == "authorize") {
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
