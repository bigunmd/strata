// GTK signal and resource adapter. All layout and transitions come from Rattle.
#include <webkit2/webkit2.h>
#include "display.hpp"
#include "runner.hpp"
#include <json/json.h>
#include <memory>

namespace desktop {
// Mirror the wire values in desktop/src/main.rt. Button events are bound by Rattle.
enum Event : Byte {
    Start = 0, App = 1, Kit = 2, Select = 3, Close = 4, Next = 5, Back = 6, Submit = 7,
    Once = 8, Session = 9, Deny = 10, Finish = 12, Return = 13, Stop = 14, Quit = 15,
    CloseActive = 16, Failure = 17, Installed = 18, Review = 19, Restore = 20, Sync = 21,
    Redeem = 22, Release = 23
};
static Byte worker, pending;
static bool closing;
static std::atomic_bool cancelled;
static string request;
static Result result;

static void send(Byte id, const string &object) {
    string script = "window.onStrataResult(" + object + ")";
    webkit_web_view_evaluate_javascript(WEBKIT_WEB_VIEW(pages[id]), script.c_str(), -1,
                                        nullptr, nullptr, nullptr, nullptr, nullptr);
}

#include "bridge.hpp"

static void error(Byte id, const string &message) {
    if (signed_tab[id]) {
        sdk_error(id, message);
        return;
    }
    // All errors are fixed strings from the trusted desktop, never page text.
    if (message.find_first_of("\"\\\n\r") != string::npos) g_error("Invalid error text");
    send(id, "{code:1,error:\"" + message + "\"}");
}

static void done(GObject *, GAsyncResult *response, gpointer) {
    Result *out = static_cast<Result *>(g_task_propagate_pointer(G_TASK(response), nullptr));
    result = std::move(*out);
    delete out;
    Byte owner = worker;
    worker = 0;
    if (!dispatch(result.code == 0 ? Finish : Failure, owner)) g_error("Unexpected completion");
    result = {};
    if (closing) gtk_widget_destroy(window);
}

static void run(Byte id) {
    if (worker || request.empty()) g_error("Unexpected launch");
    worker = id;
    cancelled = false;
    GTask *task = g_task_new(nullptr, nullptr, done, nullptr);
    struct Job { string input; std::shared_ptr<Package> app; };
    g_task_set_task_data(task, new Job{request, signed_tab[id] ? installed : nullptr},
                         +[](gpointer p) { delete static_cast<Job *>(p); });
    request.clear();
    g_task_run_in_thread(task, +[](GTask *t, gpointer, gpointer data, GCancellable *) {
        auto &job = *static_cast<Job *>(data);
        g_task_return_pointer(t, new Result(calculate(job.input, cancelled, job.app.get())), nullptr);
    });
    g_object_unref(task);
}

static void decision(GtkDialog *dialog, gint response, gpointer) {
    gtk_widget_destroy(GTK_WIDGET(dialog));
    prompt = nullptr;
    Byte id = pending;
    pending = 0;
    if (!dispatch(response == Once || response == Session ? Byte(response) : Byte(Deny), id))
        g_error("Unexpected dialog response");
    request.clear();
}

static void ask(Byte id, Frame &frame) {
    pending = id;
    prompt = gtk_message_dialog_new(GTK_WINDOW(window),
        GtkDialogFlags(GTK_DIALOG_MODAL | GTK_DIALOG_DESTROY_WITH_PARENT), GTK_MESSAGE_QUESTION,
        GTK_BUTTONS_NONE, "%s", frame.text().c_str());
    gtk_widget_set_name(prompt, "consent");
    gtk_message_dialog_format_secondary_text(GTK_MESSAGE_DIALOG(prompt), "%s", frame.text().c_str());
    gtk_dialog_add_button(GTK_DIALOG(prompt), frame.text().c_str(), GTK_RESPONSE_CANCEL);
    auto *once = gtk_dialog_add_button(GTK_DIALOG(prompt), frame.text().c_str(), Once);
    gtk_widget_set_name(once, "install");
    gtk_dialog_add_button(GTK_DIALOG(prompt), frame.text().c_str(), Session);
    gtk_dialog_set_default_response(GTK_DIALOG(prompt), GTK_RESPONSE_CANCEL);
    g_signal_connect(prompt, "response", G_CALLBACK(decision), nullptr);
    gtk_widget_show_all(prompt);
}

static void submit(WebKitUserContentManager *sender, WebKitJavascriptResult *message, gpointer data) {
    Byte id = GPOINTER_TO_UINT(data);
    if (closing || !pages[id] || sender != webkit_web_view_get_user_content_manager(WEBKIT_WEB_VIEW(pages[id])))
        return;
    JSCValue *value = webkit_javascript_result_get_js_value(message);
    if (!jsc_value_is_string(value) || (pending && !signed_tab[id])) return;
    GBytes *bytes = jsc_value_to_string_as_bytes(value);
    gsize size = 0;
    auto text = static_cast<const char *>(g_bytes_get_data(bytes, &size));
    if (signed_tab[id]) {
        if (size && size <= 2 * 1024 * 1024) receive(id, string(text, size));
        g_bytes_unref(bytes);
        return;
    }
    bool valid = size && size <= 1024 && !memchr(text, 0, size);
    if (valid) request.assign(text, size);
    g_bytes_unref(bytes);
    if (!valid || !dispatch(Submit, id)) error(id, "Invalid or inactive request.");
    if (!pending) request.clear();
}

static gboolean policy(WebKitWebView *, WebKitPolicyDecision *decision, WebKitPolicyDecisionType kind, gpointer) {
    if (kind == WEBKIT_POLICY_DECISION_TYPE_RESPONSE) return FALSE;
    auto nav = WEBKIT_NAVIGATION_POLICY_DECISION(decision);
    auto action = webkit_navigation_policy_decision_get_navigation_action(nav);
    const char *uri = webkit_uri_request_get_uri(webkit_navigation_action_get_request(action));
    if (kind == WEBKIT_POLICY_DECISION_TYPE_NAVIGATION_ACTION && g_strcmp0(uri, "about:blank") == 0)
        return FALSE;
    webkit_policy_decision_ignore(decision);
    return TRUE;
}

static void create(Byte id, Byte page) {
    if (!id || pages[id] || (page != App && page != Kit && page != Installed)) g_error("Invalid page binding");
    const char *file = page == App ? "examples/pore-volume/index.html" : "build/ui/index.html";
    gchar *html = nullptr;
    signed_tab[id] = page == Installed;
    if (signed_tab[id]) {
        // Local SDK pages may only use embedded scripts, styles and images.
        html = g_strconcat("<!doctype html><meta charset=utf-8><meta http-equiv=\"Content-Security-Policy\" "
                           "content=\"default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                           "img-src data:; base-uri 'none'; form-action 'none'; frame-src 'none'\">",
                           installed->html.c_str(), nullptr);
    }
    else if (!g_file_get_contents(file, &html, nullptr, nullptr)) g_error("Missing %s", file);
    auto *view = WEBKIT_WEB_VIEW(g_object_new(WEBKIT_TYPE_WEB_VIEW, "is-ephemeral", TRUE, nullptr));
    g_signal_connect(view, "decide-policy", G_CALLBACK(policy), nullptr);
    if (page == App || page == Installed) {
        auto manager = webkit_web_view_get_user_content_manager(view);
        g_signal_connect(manager, "script-message-received::strata", G_CALLBACK(submit), GUINT_TO_POINTER(id));
        if (!webkit_user_content_manager_register_script_message_handler(manager, "strata"))
            g_error("Cannot register the local app");
    }
    pages[id] = GTK_WIDGET(view);
    gtk_stack_add_named(GTK_STACK(stack), pages[id], std::to_string(id).c_str());
    gtk_widget_show(pages[id]);
    webkit_web_view_load_html(view, html, nullptr);
    g_free(html);
}

static bool dispatch(Byte event, Byte slot) {
    Byte input[98] = {event, slot};
    if (event == Installed && installed && !current()) {
        message("The installed file could not be verified.");
        return false;
    }
    if (event == Sync && installed) {
        string caption = installed->caption();
        memcpy(input + 2, caption.data(), caption.size());
    }
    if (event && !g_output_stream_write_all(g_subprocess_get_stdin_pipe(controller),
                                             input, event == Sync ? sizeof input : 2, nullptr, nullptr, nullptr))
        g_error("The desktop controller stopped responding");
    Frame frame;
    std::optional<ReviewText> review_request;
    bool accepted = true;
    for (Byte op = frame.next(); op != EndFrame; op = frame.next()) {
        if (op <= Caption) { widget(op, frame); continue; }
        if (op == Reject) { accepted = false; continue; }
        Byte id = frame.next();
        if (op == Manage) {
            review_request = ReviewText{id == Restore, frame.text(), frame.text(), frame.text()};
            continue;
        }
        if (id >= G_N_ELEMENTS(pages) || (op != CreatePage && !pages[id])) g_error("Invalid view reference");
        switch (op) {
        case ShowPage: gtk_stack_set_visible_child(GTK_STACK(stack), pages[id]); break;
        case Prompt: ask(id, frame); break;
        case CreatePage: create(id, frame.next()); break;
        case DestroyPage: {
            auto *old = pages[id];
            pages[id] = nullptr;
            signed_tab[id] = false;
            tickets[id] = {};
            gtk_widget_destroy(old);
            break;
        }
        case Issue: issue(id); break;
        case Launch: run(id); break;
        case CancelJob:
            if (id != worker) g_error("Unexpected stop request");
            cancelled = true;
            break;
        case Deliver:
            if (signed_tab[id]) deliver(id);
            else if (result.code < 0) error(id, "Run failed. Check the runtime and Linux sandbox.");
            else send(id, "{code:" + std::to_string(result.code) + ",output:\"" + result.data + "\"}");
            break;
        case ShowError: error(id, frame.text()); break;
        default: g_error("Unknown controller action");
        }
    }
    if (parents.size() != 1 || frame.pos != frame.used) g_error("Invalid display frame");
    if (review_request) manage(*review_request);
    return accepted;
}

static gboolean shortcut(GtkWidget *, GdkEventKey *key, gpointer) {
    if (pending || !(key->state & GDK_CONTROL_MASK)) return FALSE;
    switch (gdk_keyval_to_lower(key->keyval)) {
    case GDK_KEY_t: return dispatch(Select, 0);
    case GDK_KEY_w: return dispatch(CloseActive, 0);
    case GDK_KEY_ISO_Left_Tab:
    case GDK_KEY_Tab: return dispatch((key->state & GDK_SHIFT_MASK) ? Back : Next, 0);
    default: return FALSE;
    }
}

static void start() {
    auto flags = GSubprocessFlags(G_SUBPROCESS_FLAGS_STDIN_PIPE | G_SUBPROCESS_FLAGS_STDOUT_PIPE);
    controller = g_subprocess_new(flags, nullptr, "build/linux-x86_64/strata-desktop", nullptr);
    if (!controller) g_error("Missing Rattle controller");
    auto *css = gtk_css_provider_new();
    if (!gtk_css_provider_load_from_path(css, "build/ui/gtk.css", nullptr)) g_error("Missing UI kit");
    gtk_style_context_add_provider_for_screen(gdk_screen_get_default(), GTK_STYLE_PROVIDER(css), 600);
    g_object_unref(css);
    window = gtk_window_new(GTK_WINDOW_TOPLEVEL);
    gtk_window_set_default_size(GTK_WINDOW(window), 1150, 800);
    gtk_window_set_icon_from_file(GTK_WINDOW(window), "assets/strata.svg", nullptr);
    auto *layout = gtk_box_new(GTK_ORIENTATION_VERTICAL, 0);
    gtk_container_add(GTK_CONTAINER(window), layout);
    parents.push_back(layout);
    gtk_widget_show(layout);
    g_signal_connect(window, "key-press-event", G_CALLBACK(shortcut), nullptr);
    g_signal_connect(window, "delete-event", G_CALLBACK(+[](GtkWidget *, GdkEvent *, gpointer) -> gboolean {
        if (!worker) return FALSE;
        closing = true;
        gtk_widget_hide(window);
        dispatch(Stop, 0);
        return TRUE;
    }), nullptr);
    g_signal_connect(window, "destroy", G_CALLBACK(+[](GtkWidget *, gpointer) {
        dispatch(Quit, 0);
        gtk_main_quit();
    }), nullptr);
    dispatch(Start, 0);
    gtk_widget_show(window);
    open_library();
}

static int shutdown_controller() {
    bool ok = g_subprocess_wait_check(controller, nullptr, nullptr);
    g_object_unref(controller);
    return ok ? 0 : 1;
}
}

#ifndef STRATA_TEST
int main(int argc, char **argv) {
    gtk_init(&argc, &argv);
    desktop::start();
    gtk_main();
    return desktop::shutdown_controller();
}
#endif
