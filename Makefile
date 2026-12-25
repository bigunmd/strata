PY := .toolchain/uv-dist/bin/uv run --locked --offline python
BIN := build/linux-x86_64
COMMON := $(wildcard platform/linux-x86_64/src/*.rt) scripts/build.sh scripts/setup.sh
RUNTIME := $(BIN)/strata-runtime
EXAMPLE := $(BIN)/pore-volume
SDK_SAMPLE := build/sdk-sample/linux-x86_64/square
ECHO := $(BIN)/echo

# Upstream stage 0 shares generated mounts and the AnTT cache.
.NOTPARALLEL:
.PHONY: all python-env setup runtime pore-volume echo demo test
all: runtime pore-volume ui
setup: python-env setup-native

.PHONY: setup-native
setup-native: .toolchain/native/ready .toolchain/openssl-3.5.10/libcrypto.a
	bash scripts/seccomp-headers.sh
	bash scripts/setup.sh

python-env: .venv/.strata-ready
.venv/.strata-ready: pyproject.toml uv.lock .python-version scripts/python.sh
	bash scripts/python.sh
	touch $@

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

$(SDK_SAMPLE): $(wildcard sdk/starter/src/*.rt) $(COMMON)
	bash scripts/build.sh sdk/starter square build/sdk-sample

demo: all python-env
	@printf '4 3\n' | $(PY) -m host pore-volume --allow-cpu

test: all echo pressure python-env $(SDK_SAMPLE)
	bash examples/pore-volume/tests/run.sh $(EXAMPLE)
	$(PY) -m unittest discover -s tests -v
	$(PY) -m unittest discover -s examples/pressure-lab/tests -v

.PHONY: icons
icons: python-env
	$(PY) -m scripts.icons

.PHONY: browser test-browser
browser: all python-env
	$(PY) -m browser

# Force Xvfb even if a desktop Wayland display is available.
# Mesa workers may otherwise write to a disposable profile during teardown.
test-browser: export GSETTINGS_BACKEND := memory
test-browser: export GDK_BACKEND := x11
test-browser: export MESA_SHADER_CACHE_DISABLE := true
test-browser: all pressure python-env $(SDK_SAMPLE)
	LIBGL_ALWAYS_SOFTWARE=1 GALLIUM_DRIVER=llvmpipe xvfb-run -a $(PY) -W ignore::DeprecationWarning:gi.events -m unittest tests.browser_smoke tests.browser_sdk tests.browser_releases tests.browser_signing -v
	LIBGL_ALWAYS_SOFTWARE=1 GALLIUM_DRIVER=llvmpipe xvfb-run -a $(PY) -W ignore::DeprecationWarning:gi.events -m unittest discover -s examples/pressure-lab/tests -p 'browser_*.py' -v

# App builds stay optional. The browser does not load app makefiles.
.PHONY: publisher pressure package package-dual
publisher: python-env
	$(PY) -m scripts.package --publisher

pressure:
	$(MAKE) -f examples/pressure-lab/native.mk BIN=build/linux-x86_64 pressure

package: pressure python-env
	$(PY) -m scripts.package examples/pressure-lab

package-dual: pressure python-env
	$(PY) -m scripts.package examples/pressure-lab --dual

.PHONY: serve stop-server
serve: all python-env
	GDK_BACKEND=x11 LIBGL_ALWAYS_SOFTWARE=1 GALLIUM_DRIVER=llvmpipe $(PY) -W ignore::DeprecationWarning:gi.events -m scripts.links dist/pressure-lab-1.3.0.strata examples/pressure-lab/site

stop-server:
	$(PY) -m scripts.links stop

# The documentation build has its own lockfile and needs no GUI or Rattle toolchain.
DOCS_UV := $(if $(wildcard .toolchain/uv-dist/bin/uv),.toolchain/uv-dist/bin/uv,uv)
MKDOCS = $(DOCS_UV) run --project tools/docs --python $(shell cat .python-version) --locked mkdocs

.PHONY: docs docs-serve
docs:
	$(MKDOCS) build --strict

docs-serve:
	$(MKDOCS) serve --dev-addr 127.0.0.1:8000

.PHONY: release-demo
release-demo: all python-env
	$(PY) -m scripts.release_demo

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
native: all $(BIN)/strata-desktop $(BIN)/strata-gtk
build/ui/demo.pub: examples/square-lab/publisher.b64
	@mkdir -p $(@D)
	base64 -d $< > $@.tmp
	mv $@.tmp $@

browser-native: native build/ui/demo.pub
	@if [ -z "$$STRATA_NATIVE_KEY" ]; then \
	    export STRATA_NATIVE_KEY=build/ui/demo.pub \
	        STRATA_NATIVE_FIRST=docs/apps/square-lab/square-lab-0.1.0.strata \
	        STRATA_NATIVE_UPDATE=docs/apps/square-lab/latest.strata; \
	fi; exec $(BIN)/strata-gtk

$(BIN)/strata-desktop: $(wildcard desktop/src/*.rt) $(COMMON)
	bash scripts/build.sh desktop strata-desktop

.toolchain/native/ready: scripts/native-deps.sh
	bash $<

CRYPTO = .toolchain/openssl-3.5.10
$(CRYPTO)/libcrypto.a: scripts/native-crypto.sh
	bash $< > .toolchain/crypto.log 2>&1 || { tail -10 .toolchain/crypto.log; exit 1; }

NATIVE_LIB = .toolchain/native/usr/lib/x86_64-linux-gnu
NATIVE_DEPS = desktop/gtk.cpp desktop/tasks.hpp desktop/files.hpp desktop/display.hpp desktop/runner.hpp desktop/packages.hpp desktop/bridge.hpp desktop/catalog.hpp $(BIN)/packages.o
$(BIN)/packages.o: desktop/packages.cpp desktop/packages.hpp desktop/records.hpp desktop/runner.hpp .toolchain/native/ready $(CRYPTO)/libcrypto.a
	@mkdir -p $(@D)
	$(CXX) -std=c++20 -Wall -Wextra -Werror -O1 -isystem $(CRYPTO)/include -isystem .toolchain/native/usr/include $$(pkg-config --cflags gio-2.0 jsoncpp) -c $< -o $@.tmp
	mv $@.tmp $@

GTK_FLAGS = $(BIN)/packages.o -L$(NATIVE_LIB) -lzip $(CRYPTO)/libcrypto.a -Wl,--exclude-libs,libcrypto.a -lsqlite3 -Wl,-rpath,'$$ORIGIN/../../$(NATIVE_LIB)' -std=c++20 -Wall -Wextra -Werror -O2 $$(pkg-config --cflags --libs gtk+-3.0 webkit2gtk-4.1 gio-unix-2.0 jsoncpp)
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

$(BIN)/desktop-test: tests/desktop.cpp tests/native_library.hpp tests/native_lab.hpp tests/native_files.hpp tests/native_catalog.hpp $(NATIVE_DEPS)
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
