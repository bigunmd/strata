// Independent double-precision reference for the asymmetric two-well case.
#include "../../../desktop/runner.hpp"
#include <json/json.h>
#include <cassert>
#include <iostream>
#include <sstream>
#include <cmath>
using namespace desktop;

static std::vector<double> reference() {
    constexpr int w = 256, h = 128;
    std::vector<double> field(w * h, 250.);
    std::vector<int> free;
    for (int y = 1; y < h - 1; ++y)
        for (int x = 1; x < w - 1; ++x) {
            int i = y * w + x;
            auto inside = [&](int well) { return (x - well) * (x - well) + (y - 64) * (y - 64) <= 64; };
            if (inside(88))
                field[i] = 350;
            else if (inside(168))
                field[i] = 130;
            else
                free.push_back(i);
        }
    for (int step = 0; step < 16; ++step) {
        auto prev = field;
        for (auto i : free)
            field[i] += (prev[i - 1] + prev[i + 1] + prev[i - w] + prev[i + w] - 4 * prev[i]) / 8;
    }
    return field;
}

int main(int argc, char **argv) {
    assert(argc == 3);
    auto app = verify(read_file(argv[1]), read_file(argv[2]));
    auto run = [&](string mode, string input, int grant) {
        return calculate(input, false, &app, mode, grant, [](string) {});
    };
    for (auto mode : {"single", "multi", "cuda", "/bin/echo"})
        assert(run(mode, "x", string(mode) == "cuda" ? 1 : 2).code < 0);
    for (auto input :
         {"128 32 380 120", "256 0 380 120", "1024 32769 380 120", "256 16 200 120", "256 16 380 120 extra"}) {
        auto value = run("single", input, 1);
        assert(value.code == 2 && value.data.empty());
    }
    auto field = reference();
    for (string mode : {"single", "multi", "cuda"}) {
        if (mode == "cuda" && access("/dev/dxg", F_OK)) continue;
        int count = 0;
        auto result =
            calculate("256 16 350 130\n", false, &app, mode, mode == "cuda" ? 2 : 1, [&](string event) {
                std::istringstream stream(event);
                Json::Value data;
                stream >> data;
                if (count) {
                    assert(data["frame"].asString().size() == 25600);
                    assert(data["fraction"].asDouble() == count / 16.);
                } else if (mode == "cuda")
                    assert(!data["device"].asString().empty());
                else
                    assert(mode == "single" ? data["threads"].asInt() == 1 : data["threads"].asInt() > 1);
                ++count;
            });
        assert(!result.code && result.data.size() == field.size() * sizeof(float) && count == 17);
        double error = 0;
        for (size_t i = 0; i < field.size(); ++i) {
            float value;
            memcpy(&value, result.data.data() + i * sizeof value, sizeof value);
            assert(std::isfinite(value));
            error = std::max(error, std::abs(value - field[i]));
        }
        assert(error < .001);
        std::cout << "OK: " << mode << " vs double, max error " << error << " bar\n";
    }
}
