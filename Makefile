PY := .toolchain/uv-dist/bin/uv run --locked --offline python
BIN := build/linux-x86_64
COMMON := $(wildcard platform/linux-x86_64/src/*.rt) scripts/build.sh scripts/setup.sh
RUNTIME := $(BIN)/strata-runtime
EXAMPLE := $(BIN)/pore-volume
ECHO := $(BIN)/echo

# Upstream stage 0 shares generated mounts and the AnTT cache.
.NOTPARALLEL:
.PHONY: all python-env setup runtime pore-volume echo demo test
all: runtime pore-volume pressure
setup: python-env
	bash scripts/setup.sh

python-env: .venv/.strata-ready
.venv/.strata-ready: pyproject.toml uv.lock .python-version scripts/python.sh
	bash scripts/python.sh
	touch $@

runtime: $(RUNTIME)
pore-volume: $(EXAMPLE)
echo: $(ECHO)
$(RUNTIME): $(wildcard runtime/src/*.rt) $(COMMON)
	bash scripts/build.sh runtime strata-runtime
$(EXAMPLE): $(wildcard examples/pore-volume/src/*.rt) $(COMMON)
	bash scripts/build.sh examples/pore-volume pore-volume
$(ECHO): $(wildcard tests/echo/src/*.rt) $(COMMON)
	bash scripts/build.sh tests/echo echo

demo: all python-env
	@printf '4 3\n' | $(PY) -m host pore-volume --allow-cpu

test: all echo python-env
	bash examples/pore-volume/tests/run.sh $(EXAMPLE)
	$(PY) -m unittest discover -s tests -v
	$(PY) -m unittest discover -s examples/pressure-lab/tests -v

.PHONY: browser test-browser
browser: all python-env
	$(PY) -m browser

test-browser: all python-env
	LIBGL_ALWAYS_SOFTWARE=1 GALLIUM_DRIVER=llvmpipe xvfb-run -a $(PY) -W ignore::DeprecationWarning:gi.events -m unittest tests.browser_smoke -v
	LIBGL_ALWAYS_SOFTWARE=1 GALLIUM_DRIVER=llvmpipe xvfb-run -a $(PY) -W ignore::DeprecationWarning:gi.events -m unittest discover -s examples/pressure-lab/tests -p browser_lab.py -v

include examples/pressure-lab/native.mk
