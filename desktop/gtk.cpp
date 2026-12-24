// GTK owns widgets. Each navigation and grant transition goes through the
// persistent Rattle controller. Only the bundled WebView has a submit channel.
#include <gtk/gtk.h>
#include <webkit2/webkit2.h>
#include <gio/gunixinputstream.h>
#include <poll.h>
#include "runner.hpp"

namespace desktop {
enum Event : unsigned char { Start, Library, Kit, App, Ask, Allow, Deny, Finish, Quit, Reject };
static GSubprocess *controller;
static GtkWidget *window, *stack, *address, *tabs, *prompt, *pages[4], *headers[4], *buttons[4];
static bool busy, closing;
static string request;
static const char *titles[] = {"", "App library", "UI kit", "Pore Volume"};
static const char *urls[] = {"", "strata://library", "strata://ui-kit", "strata://pore-volume"};

static Event dispatch(Event event) {
    auto output = g_subprocess_get_stdin_pipe(controller);
    auto input = g_subprocess_get_stdout_pipe(controller);
    pollfd channel{g_unix_input_stream_get_fd(G_UNIX_INPUT_STREAM(input)), POLLIN, 0};
    unsigned char reply = 0;
    if ((event != Start && !g_output_stream_write_all(output, &event, 1, nullptr, nullptr, nullptr)) ||
        poll(&channel, 1, 1000) <= 0 || g_input_stream_read(input, &reply, 1, nullptr, nullptr) != 1 ||
        reply < Library || reply > Reject) {
        g_subprocess_force_exit(controller);
        g_error("The Rattle desktop controller stopped responding");
    }
    return Event(reply);
}

static GtkWidget *named(GtkWidget *widget, const char *id) {
    gtk_widget_set_name(widget, id);
    return widget;
}

static void add(GtkWidget *parent, GtkWidget *widget, bool expand = false) {
    gtk_box_pack_start(GTK_BOX(parent), widget, expand, expand, 0);
}

static GtkWidget *text(const char *label, const char *style) {
    auto *item = named(gtk_label_new(label), style);
    gtk_label_set_xalign(GTK_LABEL(item), 0);
    gtk_label_set_line_wrap(GTK_LABEL(item), true);
    return item;
}

static void show_page(Event target) {
    if (target < Library || target > App) return;
    for (int i = Library; i <= App; ++i) {
        auto style = gtk_widget_get_style_context(headers[i]);
        if (i == target) gtk_style_context_add_class(style, "active");
        else gtk_style_context_remove_class(style, "active");
    }
    gtk_entry_set_text(GTK_ENTRY(address), urls[target]);
    gtk_stack_set_visible_child(GTK_STACK(stack), pages[target]);
}

static GtkWidget *route(const char *title, Event event, const char *style) {
    auto *item = named(gtk_button_new_with_label(title), style);
    g_signal_connect(item, "clicked", G_CALLBACK(+[](GtkButton *, gpointer data) {
        show_page(dispatch(Event(GPOINTER_TO_INT(data))));
    }), GINT_TO_POINTER(int(event)));
    return item;
}

static void reply(const string &json) {
    string script = "window.onStrataResult(" + json + ")";
    webkit_web_view_evaluate_javascript(WEBKIT_WEB_VIEW(pages[App]), script.c_str(), -1,
                                        nullptr, nullptr, nullptr, nullptr, nullptr);
}

static void done(GObject *, GAsyncResult *response, gpointer) {
    Result *result = static_cast<Result *>(g_task_propagate_pointer(G_TASK(response), nullptr));
    busy = false;
    if (dispatch(Finish) != Finish) g_error("Unexpected completion");
    gtk_widget_set_sensitive(tabs, true);
    if (closing) gtk_widget_destroy(window);
    else if (result->code < 0) reply(R"({code:1,error:"Run failed. Check the runtime and Linux sandbox."})");
    else reply("{code:" + std::to_string(result->code) + ",output:\"" + result->data + "\"}");
    delete result;
}

static void decision(GtkDialog *dialog, gint response, gpointer) {
    gtk_widget_destroy(GTK_WIDGET(dialog));
    prompt = nullptr;
    if (dispatch(response == GTK_RESPONSE_ACCEPT ? Allow : Deny) != Allow) {
        request.clear();
        reply(R"({code:1,error:"CPU access denied."})");
        return;
    }
    busy = true;
    gtk_widget_set_sensitive(tabs, false);
    GTask *task = g_task_new(nullptr, nullptr, done, nullptr);
    g_task_set_task_data(task, g_strdup(request.c_str()), g_free);
    request.clear();
    g_task_run_in_thread(task, +[](GTask *t, gpointer, gpointer data, GCancellable *) {
        g_task_return_pointer(t, new Result(calculate(static_cast<char *>(data))), nullptr);
    });
    g_object_unref(task);
}

static void submit(WebKitUserContentManager *, WebKitJavascriptResult *message, gpointer) {
    JSCValue *value = webkit_javascript_result_get_js_value(message);
    if (closing || busy || prompt || !jsc_value_is_string(value)) return;
    GBytes *bytes = jsc_value_to_string_as_bytes(value);
    gsize size = 0;
    auto data = static_cast<const char *>(g_bytes_get_data(bytes, &size));
    bool valid = size && size <= 1024 && !memchr(data, 0, size);
    if (valid) request.assign(data, size);
    g_bytes_unref(bytes);
    if (!valid || dispatch(Ask) != Ask) {
        reply(R"({code:1,error:"Invalid or inactive request."})");
        return;
    }
    prompt = named(gtk_message_dialog_new(GTK_WINDOW(window),
        GtkDialogFlags(GTK_DIALOG_MODAL | GTK_DIALOG_DESTROY_WITH_PARENT), GTK_MESSAGE_QUESTION,
        GTK_BUTTONS_NONE, "Allow Pore Volume to use the CPU once?"), "consent");
    gtk_message_dialog_format_secondary_text(GTK_MESSAGE_DIALOG(prompt),
        "Run one calculation with the Linux sandbox. Only use trusted apps. "
        "Files and network access are restricted. This choice will not be saved.");
    gtk_dialog_add_button(GTK_DIALOG(prompt), "Cancel", GTK_RESPONSE_CANCEL);
    named(gtk_dialog_add_button(GTK_DIALOG(prompt), "Allow once", GTK_RESPONSE_ACCEPT), "install");
    gtk_dialog_set_default_response(GTK_DIALOG(prompt), GTK_RESPONSE_CANCEL);
    g_signal_connect(prompt, "response", G_CALLBACK(decision), nullptr);
    gtk_widget_show_all(prompt);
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

static GtkWidget *web(const char *file, bool app) {
    gchar *html = nullptr;
    if (!g_file_get_contents(file, &html, nullptr, nullptr)) g_error("Missing %s", file);
    auto *view = WEBKIT_WEB_VIEW(g_object_new(WEBKIT_TYPE_WEB_VIEW, "is-ephemeral", TRUE, nullptr));
    g_signal_connect(view, "decide-policy", G_CALLBACK(policy), nullptr);
    if (app) {
        auto manager = webkit_web_view_get_user_content_manager(view);
        g_signal_connect(manager, "script-message-received::strata", G_CALLBACK(submit), nullptr);
        if (!webkit_user_content_manager_register_script_message_handler(manager, "strata"))
            g_error("Cannot register the local app");
    }
    webkit_web_view_load_html(view, html, nullptr);
    g_free(html);
    return GTK_WIDGET(view);
}

static GtkWidget *library() {
    auto *body = named(gtk_box_new(GTK_ORIENTATION_VERTICAL, 16), "library");
    auto *column = gtk_box_new(GTK_ORIENTATION_VERTICAL, 16);
    gtk_widget_set_margin_start(column, 48);
    gtk_widget_set_margin_end(column, 48);
    gtk_widget_set_margin_top(column, 32);
    add(body, column);
    add(column, text("App library", "headline"));
    add(column, text("Native preview  ·  Rattle controller and GTK  ·  Bundled pages only", "hint"));
    add(column, text("AVAILABLE IN THIS WINDOW", "section"));
    for (auto item : {App, Kit}) {
        auto *row = named(gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 16), "card");
        auto *badge = text(item == App ? "PV" : "UI", "badge");
        gtk_widget_set_size_request(badge, 52, 52);
        gtk_label_set_xalign(GTK_LABEL(badge), .5);
        add(row, badge);
        auto *info = gtk_box_new(GTK_ORIENTATION_VERTICAL, 4);
        add(info, text(titles[item], "name"));
        add(info, text(item == App ? "Bundled Rattle app   ·   CPU access on request" :
                                     "Palette, typography and interactive controls", "hint"));
        add(row, info, true);
        auto *button = route("Open", item, "install");
        gtk_widget_set_valign(button, GTK_ALIGN_CENTER);
        string label = string("Open ") + titles[item];
        atk_object_set_name(gtk_widget_get_accessible(button), label.c_str());
        add(row, button);
        add(column, row);
    }
    return body;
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
    gtk_window_set_title(GTK_WINDOW(window), "Strata Browser · Native preview");
    gtk_window_set_default_size(GTK_WINDOW(window), 1100, 800);
    gtk_window_set_icon_from_file(GTK_WINDOW(window), "assets/strata.svg", nullptr);
    auto *layout = gtk_box_new(GTK_ORIENTATION_VERTICAL, 0);
    gtk_container_add(GTK_CONTAINER(window), layout);
    tabs = named(gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 6), "tabs");
    add(layout, tabs);
    auto *icon = gdk_pixbuf_new_from_file_at_scale("assets/strata.svg", 28, 28, true, nullptr);
    add(tabs, named(gtk_image_new_from_pixbuf(icon), "brand"));
    g_object_unref(icon);
    auto *bar = named(gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 12), "toolbar");
    add(layout, bar);
    address = gtk_entry_new();
    gtk_editable_set_editable(GTK_EDITABLE(address), FALSE);
    gtk_entry_set_icon_from_icon_name(GTK_ENTRY(address), GTK_ENTRY_ICON_PRIMARY, "computer-symbolic");
    atk_object_set_name(gtk_widget_get_accessible(address), "App address");
    add(bar, address, true);
    add(bar, text("Native preview", "hint"));
    stack = gtk_stack_new();
    add(layout, stack, true);
    pages[Library] = library();
    pages[Kit] = web("build/ui/index.html", false);
    pages[App] = web("examples/pore-volume/index.html", true);
    for (auto page : {Library, App, Kit}) {
        auto *header = headers[page] = named(gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 0), "header");
        auto *button = buttons[page] = route(titles[page], page, "select");
        gtk_widget_set_size_request(button, 150, -1);
        add(header, button);
        add(tabs, header);
        gtk_stack_add_named(GTK_STACK(stack), pages[page], urls[page]);
    }
    g_signal_connect(window, "delete-event", G_CALLBACK(+[](GtkWidget *, GdkEvent *, gpointer) -> gboolean {
        if (!busy) return FALSE;
        closing = true;
        gtk_widget_hide(window);
        return TRUE;
    }), nullptr);
    g_signal_connect(window, "destroy", G_CALLBACK(+[](GtkWidget *, gpointer) {
        if (dispatch(Quit) != Quit) g_error("Shutdown rejected");
        gtk_main_quit();
    }), nullptr);
    gtk_widget_show_all(window);
    show_page(dispatch(Start));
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
