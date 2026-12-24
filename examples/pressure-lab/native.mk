LAB := examples/pressure-lab/native
SOLVERS := $(BIN)/pressure-one $(BIN)/pressure-many $(BIN)/pressure-cuda
LABFLAGS := -O3 -std=c++17 -Wall -Wextra -ffp-contract=off

.PHONY: pressure
pressure: $(SOLVERS)

$(SOLVERS): $(LAB)/main.cpp $(LAB)/model.hpp examples/pressure-lab/native.mk


$(BIN)/pressure-one $(BIN)/pressure-many: $(LAB)/cpu.cpp
	@mkdir -p $(BIN)
	$(CXX) $(LABFLAGS) -fopenmp -DPARALLEL=$(if $(filter %-many,$@),1,0) $(LAB)/main.cpp $(LAB)/cpu.cpp -o $@

$(BIN)/pressure-cuda: $(LAB)/cuda.cpp $(LAB)/step.ptx
	@mkdir -p $(BIN)
	( echo 'R"PTX('; cat $(LAB)/step.ptx; echo ')PTX"' ) > build/step.inc
	$(CXX) $(LABFLAGS) -Ibuild $(LAB)/main.cpp $(LAB)/cuda.cpp -ldl -o $@
