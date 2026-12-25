BIN := build/linux-x86_64
COMMON := $(wildcard platform/linux-x86_64/src/*.rt) scripts/build.sh scripts/setup.sh
RUNTIME := $(BIN)/strata-runtime
EXAMPLE := $(BIN)/pore-volume
ECHO := $(BIN)/echo

# Upstream stage 0 shares generated mounts and the AnTT cache.
.NOTPARALLEL:
.PHONY: all setup runtime pore-volume echo demo test
all: runtime pore-volume ui
setup: setup-native native sdk

.PHONY: setup-native
setup-native: .toolchain/native/ready .toolchain/openssl-3.5.10/libcrypto.a
	bash scripts/seccomp-headers.sh
	bash scripts/setup.sh

$(BIN)/strata-isolate: platform/linux-x86_64/isolate.cpp scripts/seccomp-headers.sh
	bash scripts/seccomp-headers.sh
	@mkdir -p $(BIN)
	$(CXX) -O2 -Wall -Wextra -Werror -std=c++20 -I.toolchain/seccomp/usr/include $< -o $@.tmp -l:libseccomp.so.2 -lcrypto
	mv $@.tmp $@

runtime: $(RUNTIME) $(BIN)/strata-isolate
pore-volume: $(EXAMPLE)
echo: $(ECHO)
$(RUNTIME): $(wildcard runtime/src/*.rt) $(COMMON)
	bash scripts/build.sh runtime strata-runtime
$(EXAMPLE): $(wildcard examples/pore-volume/src/*.rt) $(COMMON)
	bash scripts/build.sh examples/pore-volume pore-volume
$(ECHO): $(wildcard tests/echo/src/*.rt) $(COMMON)
	bash scripts/build.sh tests/echo echo

demo: all sdk
	sdk/strata demo

test: all echo test-core
	bash examples/pore-volume/tests/run.sh $(EXAMPLE)
	@printf 'echo\n' | $(ECHO) | grep -qx echo

.PHONY: icons
icons:
	bash scripts/icons.sh

.PHONY: browser test-browser
browser: browser-native
test-browser: test-native pressure sdk
	bash tests/browser.sh

.PHONY: publisher pressure package package-dual
publisher: sdk
	sdk/strata local-publisher

pressure:
	$(MAKE) -f examples/pressure-lab/native.mk BIN=build/linux-x86_64 pressure

package: pressure sdk
	sdk/strata package examples/pressure-lab

package-dual: pressure sdk
	sdk/strata package-dual examples/pressure-lab

# Only the optional demo server needs CPython. It uses the standard library.
UV := $(if $(wildcard $(HOME)/.local/bin/uv),$(HOME)/.local/bin/uv,uv)
SERVER = $(UV) run --no-project --python 3.15.3 -m demo.server
.PHONY: serve stop-server release-demo
serve: native
	$(SERVER)

stop-server:
	$(SERVER) stop

release-demo: native build/ui/demo.pub
	$(SERVER) release

.PHONY: docs docs-serve
docs:
	bash tools/docs/build.sh
docs-serve:
	bash tools/docs/build.sh serve

.PHONY: ui
ui: build/ui/gtk.css build/ui/index.html build/ui/verified.svg
build/ui/verified.svg: ui/v1/tokens.css ui/v1/verified.svg.in ui/v1/compile.awk
	@mkdir -p $(@D)
	awk -f ui/v1/compile.awk $(word 1,$^) $(word 2,$^) >$@.tmp
	mv $@.tmp $@

build/ui/gtk.css: ui/v1/tokens.css ui/v1/gtk.css.in ui/v1/compile.awk
	@mkdir -p $(@D)
	awk -f ui/v1/compile.awk $(word 1,$^) $(word 2,$^) >$@.tmp
	mv $@.tmp $@

build/ui/index.html: ui/v1/gallery.html ui/v1/tokens.css ui/v1/web.css assets/strata.svg
	@mkdir -p $(@D)
	@sed '1d;$$d' assets/strata.svg > $(@D)/mark.svg
	@sed -e '/\/\* theme \*\//r ui/v1/tokens.css' -e '/\/\* theme \*\//r ui/v1/web.css' \
	    -e '/<!-- mark -->/r build/ui/mark.svg' $< > $@.tmp
	mv $@.tmp $@

.PHONY: native browser-native
native: all $(BIN)/strata-migrate $(BIN)/strata-desktop $(BIN)/strata-gtk
build/ui/demo.pub: examples/square-lab/publisher.b64
	@mkdir -p $(@D)
	base64 -d $< > $@.tmp
	mv $@.tmp $@

browser-native: native build/ui/demo.pub
	@if [ -z "$$STRATA_NATIVE_KEY" ] && [ ! -e "$${STRATA_NATIVE_PROFILE:-$$HOME/.local/share/strata-native-v1}/trust/local.pub" ]; then \
	    export STRATA_NATIVE_KEY=build/ui/demo.pub \
	        STRATA_NATIVE_FIRST=docs/apps/square-lab/square-lab-0.1.0.strata \
	        STRATA_NATIVE_UPDATE=docs/apps/square-lab/latest.strata; \
	fi; \
	if [ -z "$$STRATA_NATIVE_PROFILE" ] && [ -z "$$STRATA_NATIVE_KEY_2" ] && [ -f "$${STRATA_PROFILE:-$$HOME/.local/share/strata}/trust/local.pub" ] && [ "$$STRATA_NATIVE_KEY" = build/ui/demo.pub ]; then \
	    export STRATA_NATIVE_KEY_2="$${STRATA_PROFILE:-$$HOME/.local/share/strata}/trust/local.pub"; \
	fi; exec $(BIN)/strata-gtk

$(BIN)/strata-desktop: $(wildcard desktop/src/*.rt) $(COMMON)
	bash scripts/build.sh desktop strata-desktop

.toolchain/native/ready: scripts/native-deps.sh
	bash $<

CRYPTO = .toolchain/openssl-3.5.10
$(CRYPTO)/libcrypto.a: scripts/native-crypto.sh
	bash $< > .toolchain/crypto.log 2>&1 || { tail -10 .toolchain/crypto.log; exit 1; }

NATIVE_LIB = .toolchain/native/usr/lib/x86_64-linux-gnu
NATIVE_DEPS = desktop/gtk.cpp desktop/tasks.hpp desktop/files.hpp desktop/display.hpp desktop/runner.hpp desktop/packages.hpp desktop/bridge.hpp desktop/handoff.hpp desktop/release.hpp desktop/catalog.hpp $(BIN)/packages.o
$(BIN)/packages.o: desktop/packages.cpp desktop/https.hpp desktop/packages.hpp desktop/records.hpp desktop/runner.hpp .toolchain/native/ready $(CRYPTO)/libcrypto.a
	@mkdir -p $(@D)
	$(CXX) -std=c++20 -Wall -Wextra -Werror -O1 -isystem $(CRYPTO)/include -isystem .toolchain/native/usr/include $$(pkg-config --cflags gio-2.0 jsoncpp) -c $< -o $@.tmp
	mv $@.tmp $@

PACKAGE_FLAGS = $(BIN)/packages.o -L$(NATIVE_LIB) -lzip $(CRYPTO)/libssl.a $(CRYPTO)/libcrypto.a -Wl,--exclude-libs,libcrypto.a:libssl.a -lsqlite3 -Wl,-rpath,'$$ORIGIN/../../$(NATIVE_LIB)' -std=c++20 -Wall -Wextra -Werror -O2 $$(pkg-config --cflags --libs gio-2.0 jsoncpp)
GTK_FLAGS = $(PACKAGE_FLAGS) $$(pkg-config --cflags --libs gtk+-3.0 webkit2gtk-4.1 gio-unix-2.0)
$(BIN)/strata-gtk: $(NATIVE_DEPS)
	@mkdir -p $(@D)
	$(CXX) $< $(GTK_FLAGS) -o $@.tmp
	mv $@.tmp $@

.PHONY: test-native
test-native: native build/ui/demo.pub $(BIN)/desktop-test
	@mkdir -p build/desktop-check
	G_DEBUG=fatal-warnings GSETTINGS_BACKEND=memory GDK_BACKEND=x11 LIBGL_ALWAYS_SOFTWARE=1 GALLIUM_DRIVER=llvmpipe \
	    WEBKIT_DISABLE_COMPOSITING_MODE=1 xvfb-run -a timeout 25 $(BIN)/desktop-test
	G_DEBUG=fatal-warnings GSETTINGS_BACKEND=memory GDK_BACKEND=x11 LIBGL_ALWAYS_SOFTWARE=1 GALLIUM_DRIVER=llvmpipe \
	    WEBKIT_DISABLE_COMPOSITING_MODE=1 xvfb-run -a timeout 25 $(BIN)/desktop-test --package
	G_DEBUG=fatal-warnings GSETTINGS_BACKEND=memory GDK_BACKEND=x11 LIBGL_ALWAYS_SOFTWARE=1 GALLIUM_DRIVER=llvmpipe \
	    WEBKIT_DISABLE_COMPOSITING_MODE=1 xvfb-run -a timeout 45 $(BIN)/desktop-test --catalog

$(BIN)/desktop-test: tests/desktop.cpp tests/native_library.hpp tests/native_release.hpp tests/native_signing.hpp tests/native_lab.hpp tests/native_files.hpp tests/native_catalog.hpp $(NATIVE_DEPS)
	$(CXX) -isystem $(CRYPTO)/include -isystem .toolchain/native/usr/include $< $(GTK_FLAGS) -o $@


.PHONY: test-native-lab
test-native-lab: native build/ui/demo.pub $(BIN)/desktop-test
	@mkdir -p build/desktop-check
	@test -n "$$STRATA_NATIVE_FIRST_2" && test -n "$$STRATA_NATIVE_KEY_2" || { echo "Set the second package and trusted key. See docs/desktop.md"; exit 1; }
	G_DEBUG=fatal-warnings GSETTINGS_BACKEND=memory GDK_BACKEND=x11 LIBGL_ALWAYS_SOFTWARE=1 GALLIUM_DRIVER=llvmpipe \
	    WEBKIT_DISABLE_COMPOSITING_MODE=1 xvfb-run -a timeout 100 $(BIN)/desktop-test --lab

.PHONY: ui-bundle
ui-bundle: ui
	zip -qj -FS build/strata-ui-v1.zip ui/v1/tokens.css ui/v1/web.css build/ui/gtk.css build/ui/index.html build/ui/verified.svg ui/v1/README.md assets/strata.svg LICENSE

.PHONY: test-https
test-https: native build/ui/demo.pub $(BIN)/desktop-test
	@mkdir -p build/desktop-check
	G_DEBUG=fatal-warnings GSETTINGS_BACKEND=memory GDK_BACKEND=x11 LIBGL_ALWAYS_SOFTWARE=1 GALLIUM_DRIVER=llvmpipe \
	    WEBKIT_DISABLE_COMPOSITING_MODE=1 xvfb-run -a timeout 90 $(BIN)/desktop-test --https

.PHONY: sdk
sdk: $(BIN)/strata-sdk
$(BIN)/strata-sdk: sdk/cli.cpp sdk/sign.hpp $(BIN)/packages.o
	$(CXX) -isystem $(CRYPTO)/include -isystem .toolchain/native/usr/include $< $(PACKAGE_FLAGS) -o $@.tmp
	mv $@.tmp $@

.PHONY: migrate
migrate: $(BIN)/strata-migrate
	@test -n "$(OLD)" && test -n "$(NEW)" || { echo 'Set OLD and NEW to separate directories.'; exit 1; }
	$(BIN)/strata-migrate "$(OLD)" "$(NEW)"

$(BIN)/strata-migrate: desktop/migrate.cpp $(BIN)/packages.o
	$(CXX) $< $(PACKAGE_FLAGS) -o $@.tmp
	mv $@.tmp $@

$(BIN)/probe: tests/sandbox_probe.c
	$(CC) -pthread -Wall -Werror $< -o $@
$(BIN)/core-test: tests/native_core.cpp $(BIN)/packages.o
	$(CXX) $< $(PACKAGE_FLAGS) -o $@

.PHONY: test-core
test-core: all sdk pressure $(BIN)/solver-test $(BIN)/probe $(BIN)/core-test $(BIN)/strata-migrate
	bash tests/run.sh

$(BIN)/solver-test: examples/pressure-lab/tests/solver.cpp $(BIN)/packages.o
	$(CXX) $< $(PACKAGE_FLAGS) -o $@
