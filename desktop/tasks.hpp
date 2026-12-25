// GTK table adapter. Rattle supplies titles, task ownership, state and actions.
// Included in namespace desktop. Only the top row can control the current job.
struct TaskTable {
    GtkWidget *grid{}, *empty{}, *status{}, *bar{}, *clock{}, *percent{}, *view{}, *stop{};
    unsigned count{}, timer{};
    gint64 began{};
    double fraction = -1;
    Byte back{}, cancel{};
    string return_label, stop_label;

    static GtkWidget *cell(GtkWidget *parent, const string &text, const char *name) {
        auto *w = gtk_label_new(text.c_str());
        gtk_widget_set_name(w, name);
        gtk_label_set_xalign(GTK_LABEL(w), 0);
        gtk_container_add(GTK_CONTAINER(parent), w);
        return w;
    }
    static GtkWidget *box(GtkWidget *parent, const char *style, int col, int row) {
        auto *w = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 6);
        gtk_widget_set_name(w, style);
        gtk_widget_set_hexpand(w, col == 0 || col == 3);
        gtk_grid_attach(GTK_GRID(parent), w, col, row, 1, 1);
        return w;
    }
    void layout(Frame &frame) {
        auto *page = gtk_box_new(GTK_ORIENTATION_VERTICAL, 16);
        gtk_widget_set_name(page, "tasks");
        pages[6] = page;
        gtk_stack_add_named(GTK_STACK(stack), page, "tasks");
        cell(page, frame.text(), "headline");
        auto *scroll = gtk_scrolled_window_new(nullptr, nullptr);
        gtk_box_pack_start(GTK_BOX(page), scroll, TRUE, TRUE, 0);
        auto *body = gtk_box_new(GTK_ORIENTATION_VERTICAL, 0);
        gtk_container_add(GTK_CONTAINER(scroll), body);
        grid = gtk_grid_new();
        gtk_container_add(GTK_CONTAINER(body), grid);
        for (int c = 0; c < 6; ++c) {
            auto *header = box(grid, "column", c, 0);
            const int widths[] = {182, 112, 100, 150, 82, 148};
            gtk_widget_set_size_request(header, widths[c], -1);
            cell(header, frame.text(), "column-title");
        }
        empty = gtk_box_new(GTK_ORIENTATION_VERTICAL, 6);
        gtk_widget_set_name(empty, "empty");
        gtk_container_add(GTK_CONTAINER(body), empty);
        cell(empty, frame.text(), "name");
        cell(empty, frame.text(), "hint");
        back = frame.next();
        cancel = frame.next();
        return_label = frame.text();
        stop_label = frame.text();
        gtk_widget_show_all(page);
    }
    void tick() {
        double seconds = (g_get_monotonic_time() - began) / double(G_TIME_SPAN_SECOND);
        gchar *value = g_strdup_printf("%.1f s", seconds);
        gtk_label_set_text(GTK_LABEL(clock), value);
        g_free(value);
        if (fraction < 0) gtk_progress_bar_pulse(GTK_PROGRESS_BAR(bar));
    }
    void progress(double value) {
        if (!timer || !(value >= 0 && value <= 1 && value >= fraction)) return;
        fraction = value;
        gtk_progress_bar_set_fraction(GTK_PROGRESS_BAR(bar), value);
        gtk_label_set_text(GTK_LABEL(percent), (std::to_string(int(value * 100 + .5)) + "%").c_str());
    }
    void add(Byte slot, const string &app, const string &mode) {
        if (count) {
            gtk_widget_hide(view);
            gtk_widget_hide(stop);
        }
        if (count == 10) gtk_grid_remove_row(GTK_GRID(grid), 10);
        else ++count;
        gtk_grid_insert_row(GTK_GRID(grid), 1);
        gtk_widget_hide(empty);
        GtkWidget *cols[6];
        for (int c = 0; c < 6; ++c) cols[c] = box(grid, "task-cell", c, 1);
        auto *name = GTK_LABEL(cell(cols[0], app, "task-name"));
        gtk_label_set_ellipsize(name, PANGO_ELLIPSIZE_END);
        gtk_label_set_max_width_chars(name, 23);
        gtk_widget_set_tooltip_text(GTK_WIDGET(name), app.c_str());
        cell(cols[0], "#" + std::to_string(slot), "slot");
        auto *type = GTK_LABEL(cell(cols[1], mode, "mode"));
        gtk_label_set_max_width_chars(type, 16);
        gtk_label_set_ellipsize(type, PANGO_ELLIPSIZE_END);
        gtk_widget_set_tooltip_text(GTK_WIDGET(type), mode.c_str());
        status = cell(cols[2], "", "state");
        bar = gtk_progress_bar_new();
        gtk_widget_set_valign(bar, GTK_ALIGN_CENTER);
        gtk_box_pack_start(GTK_BOX(cols[3]), bar, TRUE, TRUE, 0);
        percent = cell(cols[3], "—", "metric");
        gtk_label_set_width_chars(GTK_LABEL(percent), 5);
        clock = cell(cols[4], "", "metric");
        auto action = [&](const string &caption, const char *style, Byte event) {
            auto *button = gtk_button_new_with_label(caption.c_str());
            gtk_widget_set_name(button, style);
            gtk_widget_set_valign(button, GTK_ALIGN_CENTER);
            g_signal_connect(button, "clicked", G_CALLBACK(click), GUINT_TO_POINTER(unsigned(event) << 8));
            gtk_container_add(GTK_CONTAINER(cols[5]), button);
            return button;
        };
        view = action(return_label, "view", back);
        stop = widgets[6] = action(stop_label, "stop", cancel);
        for (auto *column : cols) {
            gtk_style_context_add_class(gtk_widget_get_style_context(column), "current");
            gtk_widget_show_all(column);
        }
        fraction = -1;
        began = g_get_monotonic_time();
        timer = g_timeout_add(150, +[](gpointer ptr) -> gboolean {
            static_cast<TaskTable *>(ptr)->tick();
            return G_SOURCE_CONTINUE;
        }, this);
        tick();
    }
    void patch(Byte owner, Frame &frame) {
        Byte state = frame.next();
        string caption = frame.text(), badge = frame.text();
        bool interrupted = frame.next();
        if (!count) return;
        gtk_button_set_label(GTK_BUTTON(widgets[5]), badge.c_str());
        gtk_widget_set_visible(view, owner != 0);
        gtk_widget_set_visible(stop, state != 0);
        gtk_widget_set_sensitive(stop, state == 1);
        gtk_label_set_text(GTK_LABEL(status), caption.c_str());
        if (interrupted) gtk_widget_set_name(status, "interrupted");
        if (!state && timer) {
            tick();
            for (int col = 0; col < 6; ++col) {
                auto *cell = gtk_grid_get_child_at(GTK_GRID(grid), col, 1);
                gtk_style_context_remove_class(gtk_widget_get_style_context(cell), "current");
            }
            if (!interrupted) progress(1);
            if (fraction < 0) gtk_progress_bar_set_fraction(GTK_PROGRESS_BAR(bar), 0);
            g_source_remove(timer);
            timer = 0;
        }
    }
};
static TaskTable tasks;
