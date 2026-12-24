BIN := build/linux-x86_64
COMMON := $(wildcard platform/linux-x86_64/src/*.rt) scripts/build.sh scripts/setup.sh
RUNTIME := $(BIN)/strata-runtime
EXAMPLE := $(BIN)/pore-volume
ECHO := $(BIN)/echo

# Upstream stage 0 shares generated mounts and the AnTT cache.
.NOTPARALLEL:
.PHONY: all setup runtime pore-volume echo demo test
all: runtime pore-volume
setup:
	bash scripts/setup.sh

runtime: $(RUNTIME)
pore-volume: $(EXAMPLE)
echo: $(ECHO)
$(RUNTIME): $(wildcard runtime/src/*.rt) $(COMMON)
	bash scripts/build.sh runtime strata-runtime
$(EXAMPLE): $(wildcard examples/pore-volume/src/*.rt) $(COMMON)
	bash scripts/build.sh examples/pore-volume pore-volume
$(ECHO): $(wildcard tests/echo/src/*.rt) $(COMMON)
	bash scripts/build.sh tests/echo echo

demo: all
	@printf '4 3\n' | python3 -m host pore-volume --allow-cpu

test: all echo
	bash examples/pore-volume/tests/run.sh $(EXAMPLE)
	python3 -m unittest discover -s tests -v
