// Optional integration with the developer's signed example and a separately pinned key.
static gboolean lab_exercise(gpointer) {
    static int step;
    auto &lab = entries[1];
    switch (step) {
    case 0: {
        g_assert(library && lab.library && !installed && !lab.installed);
        string raw = read_file(setting("FIRST", 1)), key = read_file(setting("KEY", 1));
        auto app = verify(raw, key);
        g_assert(app.generation > 0 && app.modes.size() == 3 && app.capabilities == 3);
        size_t cert_end = 8 + key.size() - 1984;
        for (size_t offset : {cert_end - 3373, cert_end - 3309, cert_end, cert_end + 64, raw.size() - 1}) {
            string damaged = raw;
            damaged[offset] ^= 1;
            string trust = key;
            if (offset < cert_end) trust[1984 + offset - 8] ^= 1;
            refuses([&] { verify(damaged, trust); });
        }
        refuses([&] { verify(raw, key.substr(0, 32)); });
        refuses([&] { verify(read_file(first), key); });
        gtk_window_resize(GTK_WINDOW(window), 1240, 975);
        choose(32, true);
        break;
    }
    case 1:
        g_assert(installed && installed->id == "square-lab");
        choose(38, true);
        break;
    case 2:
        g_assert(lab.installed && lab.installed->id == "pressure-lab");
        g_assert(style(35, "shield") && style(41, "shield") && style(55, "locked"));
        g_assert(!gtk_widget_get_visible(widgets[56]) && style(57, "locked") && style(58, "locked"));
        check_tip(35, "Verified signature: Ed25519");
        check_tip(41, "Ed25519 + ML-DSA-65");
        check_tip(57, "CPU: no access");
        snapshot(window, "multi-library");
        gtk_button_clicked(GTK_BUTTON(widgets[31]));
        break;
    case 3:
        if (webkit_web_view_is_loading(WEBKIT_WEB_VIEW(pages[1])) || js(1, "cpu.disabled") == "true")
            return G_SOURCE_CONTINUE;
        js(1, "field.value='23';element('save').click()");
        break;
    case 4:
        if (js(1, "saved.textContent") != "Saved 23") return G_SOURCE_CONTINUE;
        key(GDK_KEY_t);
        g_assert(!gtk_widget_get_sensitive(widgets[32]) && gtk_widget_get_sensitive(widgets[38]));
        gtk_button_clicked(GTK_BUTTON(widgets[37]));
        break;
    case 5:
        if (webkit_web_view_is_loading(WEBKIT_WEB_VIEW(pages[2])) || js(2, "busy || !storageEnabled") == "true")
            return G_SOURCE_CONTINUE;
        js(2, "$('save').click()");
        break;
    case 6:
        if (js(2, "busy") == "true") return G_SOURCE_CONTINUE;
        g_assert(library->record(*installed, 1) == "23");
        g_assert(lab.library->record(*lab.installed, 1)->find("width") != string::npos);
        js(2, "$('compare').click()");
        break;
    case 7:
        if (!prompt) return G_SOURCE_CONTINUE;
        g_assert(cpu_check && gpu_check);
        gtk_dialog_response(GTK_DIALOG(prompt), GTK_RESPONSE_CANCEL);
        break;
    case 8:
        if (js(2, "busy") == "true") return G_SOURCE_CONTINUE;
        g_assert(js(2, "Object.keys(results).join()") == "web");
        js(2, "$('compare').click()");
        break;
    case 9:
        if (!prompt) return G_SOURCE_CONTINUE;
        g_assert(cpu_check && gpu_check && !gtk_toggle_button_get_active(GTK_TOGGLE_BUTTON(gpu_check)));
        gtk_dialog_response(GTK_DIALOG(prompt), Once);
        break;
    case 10:
        if (js(2, "busy") == "true") return G_SOURCE_CONTINUE;
        g_assert(js(2, "Object.keys(results).join()") == "web,single,multi");
        g_assert(js(2, "results.single.diff<=0.001 && results.multi.diff<=0.001") == "true");
        js(2, "$('compare').click()");
        break;
    case 11:
        if (!prompt) return G_SOURCE_CONTINUE;
        gtk_toggle_button_set_active(GTK_TOGGLE_BUTTON(gpu_check), true);
        snapshot(prompt, "multi-consent");
        gtk_dialog_response(GTK_DIALOG(prompt), Session);
        break;
    case 12:
        if (js(2, "busy") == "true") return G_SOURCE_CONTINUE;
        g_print("Native preview comparison: %s\n", js(2, R"JS(JSON.stringify(ids.map(k=>{
            const r=results[k];return {mode:k,ms:r.ms,diff:r.diff,gap:r.gap,error:r.error,threads:r.threads}
        })))JS").c_str());
        g_print("Device: %s\n", js(2, "$('device').textContent").c_str());
        g_assert(js(2, "ids.every(k=>results[k].ms>0 && (k==='web'||results[k].diff<=0.001)) && frames.length===17") == "true");
        break;
    case 13:
        snapshot(window, "multi-result");
        g_assert(dispatch(Select, 1));
        g_assert(style(3, "locked"));
        g_assert(dispatch(Select, 2));
        g_assert(style(3, "granted") && style(4, "granted"));
        revoke(4);
        g_assert(style(3, "granted") && style(4, "locked"));
        js(2, "$('width').value='1024';$('steps').value='32768';runModes(['single','multi']); true");
        break;
    case 14:
        if (!worker) return G_SOURCE_CONTINUE;
        g_assert(worker == 2);
        g_assert(dispatch(ShowTasks, 0) && tasks.count == 6);
        g_assert(dispatch(Close, 6) && worker == 2);
        g_assert(dispatch(Close, 2));
        gtk_button_clicked(GTK_BUTTON(widgets[5]));
        g_assert(gtk_stack_get_visible_child(GTK_STACK(stack)) == pages[6]);
        break;
    case 15:
        if (tasks.fraction <= 0) return G_SOURCE_CONTINUE;
        g_assert(worker == 2 && tasks.fraction < 1);
        snapshot(window, "task-table");
        gtk_button_clicked(GTK_BUTTON(tasks.view));
        g_assert(gtk_stack_get_visible_child(GTK_STACK(stack)) == pages[2]);
        // The in-flight process can complete, but no future launch is allowed.
        g_assert(style(3, "once") && !displayed_grants[2]);
        check_tip(3, "this action only");
        g_assert(dispatch(ShowTasks, 0));
        gtk_button_clicked(GTK_BUTTON(tasks.stop));
        break;
    case 16:
        if (worker || js(2,"busy") == "true") return G_SOURCE_CONTINUE;
        g_assert(js(2,"results.single.cancelled && !results.multi") == "true");
        g_assert(!tasks.timer && !strcmp(gtk_label_get_text(GTK_LABEL(tasks.status)), "Stopped"));
        snapshot(window, "task-stopped");
        gtk_button_clicked(GTK_BUTTON(tasks.view));
        g_assert(style(3, "locked"));
        js(2, "$('width').value='256';$('steps').value='1024';runModes(['cuda']); true");
        break;
    case 17:
        if (!prompt) return G_SOURCE_CONTINUE;
        g_assert(!cpu_check && gpu_check);
        gtk_dialog_response(GTK_DIALOG(prompt), Remember);
        break;
    case 18:
        if (worker || js(2, "busy") == "true") return G_SOURCE_CONTINUE;
        g_assert(js(2, "results.cuda.ms>0 && frames.length===17") == "true");
        g_assert(style(3, "locked") && style(4, "saved") && lab.library->access(*lab.installed) == 2);
        g_assert(!library->access(*installed));
        g_assert(dispatch(Select, 0));
        gtk_button_clicked(GTK_BUTTON(widgets[41]));
        break;
    case 19:
        g_assert(g_object_get_data(G_OBJECT(widgets[41]), "details"));
        snapshot(window, "multi-shield");
        gtk_button_clicked(GTK_BUTTON(widgets[41]));
        g_assert(dispatch(Close, 2));
        test_files(lab);
        gtk_button_clicked(GTK_BUTTON(widgets[61]));
        break;
    case 20:
        snapshot(window, "task-menu");
        g_print("OK: two signed apps, signature checks, separate storage, Web, CPU, CUDA, detach, stop, retry\n");
        gtk_window_close(GTK_WINDOW(window));
        return G_SOURCE_REMOVE;
    }
    ++step;
    return G_SOURCE_CONTINUE;
}
