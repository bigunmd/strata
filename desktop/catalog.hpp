// Only the visible cards and open tabs need resident package handles.
// A tab retains its original Entry even when the user changes pages.
struct Listing {
    string path, id;
    unsigned pin;
    bool installed;
};
static std::vector<Listing> catalog;
static std::map<unsigned, string> publishers;
static std::array<Byte, 3> cards{8,8,8};
static size_t page_number;
static string root;
constexpr unsigned local_pin=100000000;
static string pin_key(unsigned pin) { return pin==local_pin ? "" : publishers.at(pin); }

static bool in_use(const Entry &entry) {
    return std::find(std::begin(signed_tab), std::end(signed_tab), &entry) != std::end(signed_tab);
}

static string legacy_path(unsigned pin) {
    return pin ? root + "/entry-" + std::to_string(pin + 1) : root;
}

static void bind_entry(Byte index, const Listing &item) {
    auto &entry = entries[index];
    if (in_use(entry)) g_error("Cannot replace a live handle");
    entry = {};
    entry.path = item.path;
    entry.pin = item.pin;
    entry.library = std::make_unique<Library>(item.path, pin_key(item.pin));
    refresh(index);
}

static void render_page(size_t page) {
    std::vector<const Listing *> active;
    for (const auto &item : catalog) if (item.installed) active.push_back(&item);
    size_t pages = std::max<size_t>(1, (active.size()+2)/3);
    page_number = std::min(page, pages - 1);
    cards.fill(8);
    // Reserve all existing owners and any cards that stay on screen.
    bool reserved[8]{};
    for (Byte h = 0; h < 8; ++h) {
        reserved[h] = in_use(entries[h]);
        for (size_t row = 0; row < cards.size() && page_number*3+row < active.size(); ++row) {
            if (entries[h].path != active[page_number*3+row]->path) continue;
            cards[row] = h;
            reserved[h] = true;
        }
    }
    for (size_t row = 0; row < cards.size() && page_number*3+row < active.size(); ++row) {
        if (cards[row] != 8) continue;
        auto free = std::find(std::begin(reserved), std::end(reserved), false);
        if (free == std::end(reserved)) g_error("Missing card handle");
        *free = true;
        cards[row] = Byte(free-reserved);
        bind_entry(cards[row], *active[page_number*3+row]);
    }
    Byte flags = (page_number ? 1 : 0) | (page_number + 1 < pages ? 2 : 0);
    if (!dispatch(Bind, flags)) g_error("Cannot bind library page");
    string counter = std::to_string(page_number + 1) + " / " + std::to_string(pages);
    gtk_label_set_text(GTK_LABEL(widgets[71]), counter.c_str());
}

static void open_library() {
    const char *location = g_getenv("STRATA_NATIVE_PROFILE");
    root = location ? location : string(g_get_user_data_dir()) + "/strata-native-v1";
    namespace fs = std::filesystem;
    catalog.clear();
    publishers.clear();
    for (auto &entry : entries) {
        if (in_use(entry)) g_error("Cannot reload a live library");
        entry = {};
    }
    std::map<unsigned, string> configured;
    if (auto *key = setting("KEY", 0)) configured.emplace(0, key);
    if (configured.empty() && fs::exists(root+"/trust/local.pub")) configured.emplace(0,root+"/trust/local.pub");
    auto **names = g_listenv();
    const std::regex pin_name("STRATA_NATIVE_KEY_([1-9][0-9]{0,7})");
    for (auto **p = names; *p; ++p) {
        std::cmatch match;
        if (std::regex_match(*p, match, pin_name) && match[1] != "1")
            configured.emplace(std::stoul(match[1]) - 1, g_getenv(*p));
    }
    g_strfreev(names);
    try {
        string warning;
        for (const auto &[pin, path] : configured) {
            try { publishers.emplace(pin, read_file(path, 70000)); }
            catch (const std::exception &e) { warning = e.what(); }
        }

        if (g_mkdir_with_parents(root.c_str(), 0700)) throw std::runtime_error("Cannot open this profile.");
        std::vector<std::pair<unsigned,string>> paths;
        for (const auto &[pin, key] : publishers) {
            auto path = legacy_path(pin);
            if (!pin || fs::exists(path + "/native.sqlite")) paths.emplace_back(pin, path);
        }
        const std::regex pattern("app-([1-9][0-9]{0,7})-([a-z][a-z0-9-]{0,62})");
        for (auto &dir : fs::directory_iterator(root)) {
            string name = dir.path().filename();
            std::smatch match;
            if (std::regex_match(name,std::regex("approved-[a-z][a-z0-9-]{0,62}")) && fs::exists(dir.path()/"native.sqlite")) {
                paths.emplace_back(local_pin,dir.path());
                continue;
            }
            if (!std::regex_match(name, match, pattern) || !fs::exists(dir.path() / "native.sqlite")) continue;
            unsigned pin = std::stoul(match[1])-1;
            if (publishers.contains(pin)) paths.emplace_back(pin, dir.path());
        }
        std::sort(paths.begin(), paths.end());
        for (const auto &[pin, path] : paths) {
            try {
                auto db = std::make_unique<Library>(path, pin_key(pin));
                auto app = db->load();
                string id = app ? app->id : db->retained_id();
                if (!id.empty()) catalog.push_back({path,id,pin,bool(app)});
                if (path == root) {
                    entries[0].path = path;
                    entries[0].library = std::move(db);
                    refresh(0);
                }
            } catch (const std::exception &e) {
                // A broken entry must not hide other publishers' verified apps.
                warning = e.what();
            }
        }
        render_page(0);
        gtk_widget_set_sensitive(widgets[76],warning.empty() && !publishers.empty());
        if (!warning.empty()) {
            gtk_widget_set_sensitive(widgets[70], FALSE);
            gtk_widget_set_tooltip_text(widgets[75], warning.c_str());
        }
        gtk_widget_set_visible(widgets[75], !warning.empty());
    } catch (const std::exception &e) {
        publishers.clear();
        gtk_label_set_text(GTK_LABEL(widgets[75]), e.what());
        gtk_widget_show(widgets[75]);
        gtk_widget_set_sensitive(widgets[70], FALSE);
        gtk_widget_set_sensitive(widgets[76], FALSE);
    }
}
