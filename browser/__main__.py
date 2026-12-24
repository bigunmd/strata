from .window import Browser, Gtk

window = Browser()
window.connect("destroy", Gtk.main_quit)
window.show_all()
Gtk.main()
