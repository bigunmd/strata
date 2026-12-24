#include "model.hpp"
#include <iostream>

int main() {
    int width, steps, high, low;
    char extra;
    if (!(std::cin >> width >> steps >> high >> low) || (std::cin >> extra) ||
        width < 256 || width > 1024 || width % 128 ||
        steps < 16 || steps > 32768 || steps % 16 ||
        high < 260 || high > 400 || low < 100 || low > 240) {
        std::fprintf(stderr, "Invalid simulation input.\n");
        return 2;
    }
    try {
        Model model(width, steps, high, low);
        solve(model);
        auto &field = model.a;
        return std::fwrite(field.data(), sizeof(float), field.size(), stdout) == field.size() ? 0 : 4;
    } catch (const std::exception &error) {
        std::fprintf(stderr, "%s\n", error.what());
        return 5;
    }
}
