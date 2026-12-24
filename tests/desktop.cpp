// Separate executable. The regular desktop has no auto-consent or test bridge.
#define STRATA_TEST
#include "../desktop/gtk.cpp"
using namespace desktop;

static void snapshot(GtkWidget *widget, const char *name) {
    auto *w = gtk_widget_get_window(widget);
    auto *pixels = gdk_pixbuf_get_from_window(w, 0, 0, gdk_window_get_width(w), gdk_window_get_height(w));
    string path = "build/desktop-check/" + string(name) + ".png";
    g_assert(gdk_pixbuf_save(pixels, path.c_str(), "png", nullptr, nullptr));
    g_object_unref(pixels);
}

static string js(Event page, const char *source) {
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

static gboolean exercise(gpointer) {
    static int step;
    switch (step) {
    case 0:
        if (webkit_web_view_is_loading(WEBKIT_WEB_VIEW(pages[App])) ||
            webkit_web_view_is_loading(WEBKIT_WEB_VIEW(pages[Kit]))) return G_SOURCE_CONTINUE;
        snapshot(window, "native");
        g_assert(dispatch(Allow) == Reject);
        g_assert(dispatch(Ask) == Reject);
        gtk_button_clicked(GTK_BUTTON(buttons[Kit]));
        break;
    case 1:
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
                    ['tint','hover'],['rail-ink','rail-hover']].every(([light,dark])=>
                (luminance(light)+.05)/(luminance(dark)+.05)>=4.5);
        })())JS") == "true");
        g_assert(js(Kit, "form.requestSubmit();feedback.textContent") == "Preview updated.");
        g_assert(js(Kit, "form.reset();document.querySelector('#sample').textContent") == "App library");
        snapshot(window, "kit");
        gtk_button_clicked(GTK_BUTTON(buttons[App]));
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
        gtk_dialog_response(GTK_DIALOG(prompt), GTK_RESPONSE_ACCEPT);
        break;
    case 6:
        if (busy || js(App, "result.dataset.state") == "running") return G_SOURCE_CONTINUE;
        g_print("Pore Volume: %s\n", js(App, "result.textContent").c_str());
        g_assert(js(App, "result.textContent") == "2058 L");
        snapshot(window, "pore");
        js(App, "cols.value='65';rows.value='64';button.click()");
        break;
    case 7:
        if (!prompt) return G_SOURCE_CONTINUE;
        gtk_dialog_response(GTK_DIALOG(prompt), GTK_RESPONSE_ACCEPT);
        break;
    case 8:
        if (busy || js(App, "result.dataset.state") == "running") return G_SOURCE_CONTINUE;
        g_assert(js(App, "result.textContent") == "Grid exceeds the 4,096-cell limit.");
        gtk_button_clicked(GTK_BUTTON(buttons[Library]));
        g_assert(gtk_stack_get_visible_child(GTK_STACK(stack)) == pages[Library]);
        gtk_window_close(GTK_WINDOW(window));
        return G_SOURCE_REMOVE;
    }
    ++step;
    return G_SOURCE_CONTINUE;
}

int main(int argc, char **argv) {
    gtk_init(&argc, &argv);
    start();
    g_timeout_add(350, exercise, nullptr);
    gtk_main();
    int status = shutdown_controller();
    if (!status) g_print("OK: navigation, WebKit, grant expiry, denial, sandbox, result, refusal and shutdown\n");
    return status;
}
