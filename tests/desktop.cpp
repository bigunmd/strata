// Separate executable. The regular desktop has no auto-consent or test bridge.
#define STRATA_TEST
#include "../desktop/gtk.cpp"
#include <fstream>
#include <thread>
using namespace desktop;

static void snapshot(GtkWidget *widget, const char *name) {
    auto *w = gtk_widget_get_window(widget);
    auto *pixels = gdk_pixbuf_get_from_window(w, 0, 0, gdk_window_get_width(w), gdk_window_get_height(w));
    string path = "build/desktop-check/" + string(name) + ".png";
    g_assert(gdk_pixbuf_save(pixels, path.c_str(), "png", nullptr, nullptr));
    g_object_unref(pixels);
}

static string js(Byte page, const char *source) {
    string answer;
    auto *loop = g_main_loop_new(nullptr, false);
    struct Query { string *out; GMainLoop *loop; } query{&answer, loop};
    auto finish = +[](GObject *object, GAsyncResult *response, gpointer data) {
        auto &q = *static_cast<Query *>(data);
        GError *error = nullptr;
        auto *result = webkit_web_view_evaluate_javascript_finish(WEBKIT_WEB_VIEW(object), response, &error);
        g_assert_no_error(error);
        gchar *value = jsc_value_to_string(result);
        *q.out = value;
        g_free(value);
        g_object_unref(result);
        g_main_loop_quit(q.loop);
    };
    webkit_web_view_evaluate_javascript(WEBKIT_WEB_VIEW(pages[page]), source, -1,
                                        nullptr, nullptr, nullptr, finish, &query);
    g_main_loop_run(loop);
    g_main_loop_unref(loop);
    return answer;
}

static void key(guint code, bool shift = false) {
    GdkEventKey event{};
    event.state = GDK_CONTROL_MASK | (shift ? guint(GDK_SHIFT_MASK) : 0u);
    event.keyval = code;
    g_assert(shortcut(window, &event, nullptr));
}

static bool style(int id, const char *name) {
    return gtk_widget_get_visible(widgets[id]) && !strcmp(gtk_widget_get_name(widgets[id]), name);
}

static void check_tip(int id, const char *expected) {
    gchar *tip = gtk_widget_get_tooltip_text(widgets[id]);
    g_assert(tip && strstr(tip, expected));
    g_assert_cmpstr(atk_object_get_name(gtk_widget_get_accessible(widgets[id])), ==, tip);
    g_free(tip);
}

static void revoke(int id) {
    gtk_button_clicked(GTK_BUTTON(widgets[id]));
    auto *details = GTK_BIN(g_object_get_data(G_OBJECT(widgets[id]), "details"));
    g_assert(details);
    GList *controls = gtk_container_get_children(GTK_CONTAINER(gtk_bin_get_child(details)));
    auto *action = GTK_BUTTON(g_list_last(controls)->data);
    g_assert(action);
    gtk_button_clicked(action);
    g_list_free(controls);
}

static gboolean exercise(gpointer) {
    static int step;
    switch (step) {
    case 0: {
        snapshot(window, "native");
        g_assert(!dispatch(Files, 0));
        gtk_button_clicked(GTK_BUTTON(widgets[61]));
        g_assert(gtk_widget_get_visible(GTK_WIDGET(gtk_menu_button_get_popover(GTK_MENU_BUTTON(widgets[61])))));
        gtk_button_clicked(GTK_BUTTON(widgets[63]));
        g_assert(gtk_stack_get_visible_child(GTK_STACK(stack)) == pages[6] && !tasks.count);
        auto *original = pages[6];
        key(GDK_KEY_Escape, true);
        g_assert(original == pages[6]);
        key(GDK_KEY_w);
        g_assert(!gtk_widget_get_visible(widgets[16]));
        g_assert(!dispatch(Once, 0));
        g_assert(!dispatch(Submit, 0));
        g_assert(!dispatch(Select, 250));
        gtk_button_clicked(GTK_BUTTON(widgets[7]));
        g_assert(pages[1]);
        gtk_button_clicked(GTK_BUTTON(widgets[20]));
        gtk_button_clicked(GTK_BUTTON(widgets[8]));
        break;
    }
    case 1:
        if (webkit_web_view_is_loading(WEBKIT_WEB_VIEW(pages[Kit])) ||
            webkit_web_view_is_loading(WEBKIT_WEB_VIEW(pages[App]))) return G_SOURCE_CONTINUE;
        g_assert(gtk_stack_get_visible_child(GTK_STACK(stack)) == pages[Kit]);
        g_assert(js(Kit, "palette.children.length") == "8");
        g_assert(js(Kit, "palette.children[2].click();token.textContent") == "--aqua: #08dfbe;");
        g_assert(js(Kit, "typeof window.webkit?.messageHandlers?.strata") == "undefined");
        g_assert(js(Kit, R"JS((()=>{
            const root = getComputedStyle(document.documentElement);
            function luminance(name) {
                const channels = root.getPropertyValue('--'+name).match(/[0-9a-f]{2}/gi).map(s => {
                    const x = parseInt(s,16)/255;
                    return x<=.04045?x/12.92:Math.pow((x+.055)/1.055,2.4);
                });
                return channels[0]*.2126 + channels[1]*.7152 + channels[2]*.0722;
            }
            return [['surface','action'],['canvas','muted'],['mint','rail'],['surface','danger'],
                    ['danger-tint','danger'],['subtle','ink'],['tint','hover'],['rail-ink','rail-hover']].every(([light,dark])=>
                (luminance(light)+.05)/(luminance(dark)+.05)>=4.5);
        })())JS") == "true");
        g_assert(js(Kit, "form.requestSubmit();feedback.textContent") == "Preview updated.");
        g_assert(js(Kit, "form.reset();document.querySelector('#sample').textContent") == "App library");
        snapshot(window, "kit");
        gtk_button_clicked(GTK_BUTTON(widgets[21]));
        break;
    case 2:
        g_assert(gtk_stack_get_visible_child(GTK_STACK(stack)) == pages[App]);
        js(App, "button.click()");
        break;
    case 3:
        if (!prompt) return G_SOURCE_CONTINUE;
        snapshot(prompt, "permission");
        gtk_dialog_response(GTK_DIALOG(prompt), GTK_RESPONSE_CANCEL);
        break;
    case 4:
        g_assert(js(App, "result.textContent") == "CPU access denied.");
        js(App, "button.click()");
        break;
    case 5:
        if (!prompt) return G_SOURCE_CONTINUE;
        gtk_dialog_response(GTK_DIALOG(prompt), Once);
        break;
    case 6:
        if (worker || js(App, "result.dataset.state") == "running") return G_SOURCE_CONTINUE;
        g_print("Pore Volume: %s\n", js(App, "result.textContent").c_str());
        g_assert(js(App, "result.textContent") == "2058 L");
        snapshot(window, "pore");
        js(App, "cols.value='65';rows.value='64';button.click()");
        break;
    case 7:
        if (!prompt) return G_SOURCE_CONTINUE;
        gtk_dialog_response(GTK_DIALOG(prompt), Once);
        break;
    case 8:
        if (worker || js(App, "result.dataset.state") == "running") return G_SOURCE_CONTINUE;
        g_assert(js(App, "result.textContent") == "Grid exceeds the 4,096-cell limit.");
        gtk_button_clicked(GTK_BUTTON(widgets[20]));
        gtk_button_clicked(GTK_BUTTON(widgets[7]));
        g_assert(pages[3] && pages[3] != pages[1]);
        break;
    case 9:
        if (webkit_web_view_is_loading(WEBKIT_WEB_VIEW(pages[3]))) return G_SOURCE_CONTINUE;
        g_assert(js(3, "cols.value") == "4");
        g_assert(js(1, "cols.value") == "65");
        js(3, "button.click()");
        break;
    case 10:
        if (!prompt) return G_SOURCE_CONTINUE;
        g_assert(!dispatch(Once, 1));
        gtk_dialog_response(GTK_DIALOG(prompt), Session);
        g_assert(worker == 3);
        g_assert(!dispatch(Finish, 1));
        gtk_button_clicked(GTK_BUTTON(widgets[21]));
        break;
    case 11:
        if (worker) return G_SOURCE_CONTINUE;
        g_assert(style(3, "locked"));
        g_assert(js(1, "cols.value") == "65");
        g_assert(js(3, "result.textContent") == "2058 L");
        js(1, "cols.value='4';rows.value='3';button.click()");
        break;
    case 12:
        if (!prompt) return G_SOURCE_CONTINUE;
        gtk_dialog_response(GTK_DIALOG(prompt), Once);
        g_assert(worker == 1 && style(3, "once"));
        g_assert(dispatch(Close, 1));
        g_assert(!gtk_widget_get_visible(widgets[11]));
        g_assert(!dispatch(Select, 1));
        gtk_button_clicked(GTK_BUTTON(widgets[23]));
        break;
    case 13:
        if (worker) return G_SOURCE_CONTINUE;
        g_assert(style(3, "granted"));
        g_assert(gtk_widget_get_visible(widgets[5]));
        snapshot(window, "detached");
        g_assert(dispatch(Return, 0));
        g_assert(gtk_stack_get_visible_child(GTK_STACK(stack)) == pages[1]);
        g_assert(style(3, "locked"));
        g_assert(js(1, "result.textContent") == "2058 L");
        gtk_button_clicked(GTK_BUTTON(widgets[23]));
        break;
    case 14:
        snapshot(window, "tabs");
        revoke(3);
        g_assert(style(3, "locked"));
        js(3, "button.click()");
        break;
    case 15:
        if (!prompt) return G_SOURCE_CONTINUE;
        gtk_dialog_response(GTK_DIALOG(prompt), Once);
        g_assert(worker == 3);
        gtk_button_clicked(GTK_BUTTON(widgets[6]));
        g_assert(cancelled);
        break;
    case 16:
        if (worker) return G_SOURCE_CONTINUE;
        g_assert(js(3, "result.textContent") == "Calculation stopped.");
        js(3, "button.click()");
        break;
    case 17:
        if (!prompt) return G_SOURCE_CONTINUE;
        gtk_dialog_response(GTK_DIALOG(prompt), Once);
        break;
    case 18:
        if (worker) return G_SOURCE_CONTINUE;
        g_assert(js(3, "result.textContent") == "2058 L");
        // Close a background view through its actual tab button.
        {
            GList *children = gtk_container_get_children(GTK_CONTAINER(widgets[11]));
            gtk_button_clicked(GTK_BUTTON(g_list_last(children)->data));
            g_list_free(children);
        }
        g_assert(!pages[1] && gtk_stack_get_visible_child(GTK_STACK(stack)) == pages[3]);
        key(GDK_KEY_Tab);
        g_assert(gtk_stack_get_visible_child(GTK_STACK(stack)) == pages[0]);
        for (int i = 0; i < 3; ++i) {
            g_assert(dispatch(App, 0));
            g_assert(dispatch(Select, 0));
        }
        g_assert(!dispatch(App, 0));
        g_assert(dispatch(ShowTasks, 0));
        g_assert(dispatch(Close, 6));
        g_assert(dispatch(Select, 0));
        g_assert(!gtk_widget_get_sensitive(widgets[7]));
        g_assert(!gtk_widget_get_sensitive(widgets[8]));
        break;
    case 19:
        snapshot(window, "full");
        key(GDK_KEY_ISO_Left_Tab, true);
        g_assert(gtk_stack_get_visible_child(GTK_STACK(stack)) == pages[5]);
        key(GDK_KEY_w);
        g_assert(!pages[5]);
        key(GDK_KEY_t);
        for (Byte i = 1; i <= 4; ++i) g_assert(dispatch(Close, i));
        g_assert(gtk_stack_get_visible_child(GTK_STACK(stack)) == pages[0]);
        g_assert(!dispatch(Close, 0));
        g_assert(dispatch(App, 0));
        break;
    case 20:
        if (webkit_web_view_is_loading(WEBKIT_WEB_VIEW(pages[1]))) return G_SOURCE_CONTINUE;
        js(1, "button.click()");
        break;
    case 21: {
        if (!prompt) return G_SOURCE_CONTINUE;
        gtk_dialog_response(GTK_DIALOG(prompt), Once);
        g_assert(worker == 1);
        gboolean handled = false;
        g_signal_emit_by_name(window, "delete-event", nullptr, &handled);
        g_assert(handled && closing && cancelled);
        return G_SOURCE_REMOVE;
    }
    }
    ++step;
    return G_SOURCE_CONTINUE;
}

// Confirm cancellation after an owned child has actually started, independently
// of the very short bundled computation and the race to cancel during startup.
static void check_stop() {
    char sleep[] = "/usr/bin/sleep", duration[] = "3";
    char *args[] = {sleep, duration, nullptr};
    std::atomic_bool stop{};
    auto start_time = g_get_monotonic_time();
    // Before GTK starts the main thread owns exactly this one test process.
    auto children = "/proc/self/task/" + std::to_string(getpid()) + "/children";
    std::thread sender([&] {
        pid_t child;
        while (!(std::ifstream(children) >> child)) {
            g_assert(g_get_monotonic_time() - start_time < G_TIME_SPAN_SECOND);
            g_usleep(1000);
        }
        stop = true;
    });
    auto reply = invoke(args, "", stop);
    sender.join();
    g_assert(reply.code == -1 && g_get_monotonic_time() - start_time < 2 * G_TIME_SPAN_SECOND);
    g_assert(waitpid(-1, nullptr, WNOHANG) == -1 && errno == ECHILD);
}

#include "native_library.hpp"
#include "native_release.hpp"
#include "native_signing.hpp"
#include "native_files.hpp"
#include "native_lab.hpp"
#include "native_catalog.hpp"

int main(int argc, char **argv) {
    if (argc == 2 && string(argv[1]) == "--reopen") {
        gtk_init(&argc, &argv);
        start();
        g_assert(installed && installed->version == "0.2.0");
        gtk_button_clicked(GTK_BUTTON(widgets[31]));
        g_timeout_add(150, +[](gpointer) -> gboolean {
            if (webkit_web_view_is_loading(WEBKIT_WEB_VIEW(pages[1])) || js(1, "saved.textContent") == "")
                return G_SOURCE_CONTINUE;
            static int stage;
            g_assert(js(1, "saved.textContent") == "Restored 42");
            if (!stage) {
                g_assert(!worker && !prompt && style(3, "saved") && style(1, "shield"));
                check_tip(1, "Ed25519");
                check_tip(3, "remembered");
                snapshot(window, "sdk-restart");
                js(1, "cpu.click()");
                ++stage;
                return G_SOURCE_CONTINUE;
            }
            if (stage == 1) {
                g_assert(!prompt);
                if (worker || js(1, "cpu.disabled") == "true") return G_SOURCE_CONTINUE;
                g_assert(js(1, "result.value") == "1764");
                g_assert(dispatch(Select, 0));
                gtk_button_clicked(GTK_BUTTON(widgets[31]));
                g_assert(pages[2] && style(3, "saved"));
                g_assert(dispatch(Select, 0) && style(55, "saved"));
                revoke(55);
                g_assert(!library->access(*installed) && style(55, "locked"));
                g_assert(dispatch(Select, 2) && style(3, "locked"));
                g_assert(dispatch(Select, 1) && style(3, "locked"));
                js(1, "cpu.click()");
                ++stage;
                return G_SOURCE_CONTINUE;
            }
            if (!prompt) return G_SOURCE_CONTINUE;
            gtk_dialog_response(GTK_DIALOG(prompt), GTK_RESPONSE_CANCEL);
            g_assert(!worker);
            gtk_window_close(GTK_WINDOW(window));
            return G_SOURCE_REMOVE;
        }, nullptr);
        gtk_main();
        return shutdown_controller();
    }
    bool local = argc == 2 && string(argv[1]) == "--local";
    bool signing = argc == 2 && string(argv[1]) == "--signing";
    bool network = argc == 2 && string(argv[1]) == "--https";
    bool many = argc == 2 && string(argv[1]) == "--catalog";
    bool lab = argc == 2 && string(argv[1]) == "--lab";
    g_unsetenv("STRATA_NATIVE_KEY_3");
    if (!lab) g_unsetenv("STRATA_NATIVE_KEY_2");
    check_stop();
    gchar *root = g_dir_make_tmp("strata-native-XXXXXX", nullptr);
    g_assert(root);
    g_setenv("STRATA_NATIVE_PROFILE", root, TRUE);
    g_setenv("STRATA_NATIVE_KEY", "build/ui/demo.pub", TRUE);
    g_setenv("STRATA_NATIVE_FIRST", first.c_str(), TRUE);
    g_setenv("STRATA_NATIVE_UPDATE", latest.c_str(), TRUE);
    if (many) seed_catalog(root);
    gtk_init(&argc, &argv);
    start();
    bool sdk = argc == 2 && string(argv[1]) == "--package";
    g_timeout_add(330, local ? local_exercise : signing ? signing_exercise : network ? network_exercise : many ? exercise_catalog : lab ? lab_exercise : sdk ? sdk_exercise : exercise, nullptr);
    gtk_main();
    g_assert(!worker && (local || signing || network || many || lab || sdk || closing));
    int status = shutdown_controller();
    if (many) {
        for (auto &entry : entries) entry = {};
        for (const auto &item : catalog) {
            g_assert(item.path == root || item.path.starts_with(string(root) + "/app-1-"));
            g_assert(!unlink((item.path + "/native.sqlite").c_str()));
            if (item.path != root) g_assert(!rmdir(item.path.c_str()));
        }
        g_assert(!unlink((string(root) + "/selected.strata").c_str()));
        g_assert(!unlink((string(root) + "/publisher.pub").c_str()));
        g_assert(!rmdir(root));
        g_free(root);
        g_print("OK: nine signed apps, five live owners, paging, remove, cancel, reinstall and erase\n");
        return status;
    }
    std::vector<string> test_stores;
    for (auto &entry : entries) if (entry.library && entry.installed)
        test_stores.push_back(entry.library->folder(*entry.installed));
    if (sdk) library.reset();
    if (sdk && !status) {
        char option[] = "--reopen";
        char *child[] = {argv[0], option, nullptr};
        int rc;
        g_assert(g_spawn_sync(nullptr, child, nullptr, G_SPAWN_DEFAULT, nullptr, nullptr,
                              nullptr, nullptr, &rc, nullptr) && rc == 0);
        g_print("OK: restored 42 and CPU access in a fresh GTK process, revoked in both tabs\n");
    }
    for (const string &folder : test_stores) {
        g_assert(folder.starts_with(string(root) + "/"));
        g_assert(!unlink((folder + "/records.sqlite").c_str()) && !rmdir(folder.c_str()));
    }
    library.reset();
    entries[1].library.reset();
    if (local) {
        unlink((string(root)+"/approved-pressure-lab/native.sqlite").c_str());
        rmdir((string(root)+"/approved-pressure-lab").c_str());
    }
    unlink((string(root) + "/entry-2/native.sqlite").c_str());
    rmdir((string(root) + "/entry-2").c_str());
    unlink((string(root) + "/native.sqlite").c_str());
    rmdir(root);
    g_free(root);
    if (!local && !signing && !network && !lab && !sdk && !status) g_print("OK: layout, duplicate tabs, grants, job return, stop, retry, limits and shutdown\n");
    return status;
}
