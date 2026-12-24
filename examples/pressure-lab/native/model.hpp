#pragma once

#include <algorithm>
#include <cstdio>
#include <stdexcept>
#include <string>
#include <vector>

struct Model {
    int width, height, steps;
    std::vector<float> a, b;
    std::vector<unsigned char> fixed;

    Model(int w, int count, int high, int low)
        : width(w), height(w / 2), steps(count), a(w * height, 250), fixed(a.size()) {
        int radius = w / 32;
        for (int y = 0; y < height; ++y) {
            for (int x = 0; x < w; ++x) {
                int i = y * w + x;
                int dx = std::min(x, w - x) - w * 11 / 32;
                int dy = y - height / 2;
                bool well = dx * dx + dy * dy <= radius * radius;
                fixed[i] = well || !x || !y || x == w - 1 || y == height - 1;
                if (well) a[i] = x < w / 2 ? high : low;
            }
        }
        b = a;
    }

    // Quantize only the 16 preview frames. The final result is full-resolution float32.
    void snapshot(int step, const float *field) const {
        static const char hex[] = "0123456789abcdef";
        std::string pixels;
        pixels.reserve(160 * 80 * 2);
        for (int y = 0; y < 80; ++y) {
            for (int x = 0; x < 160; ++x) {
                float p = field[(y * height / 80) * width + x * width / 160];
                int value = int((p - 100.0) * 0.85 + 0.5);
                pixels += hex[value / 16];
                pixels += hex[value % 16];
            }
        }
        std::fprintf(stderr, "{\"fraction\":%.4f,\"frame\":\"%s\"}\n",
                     double(step) / steps, pixels.c_str());
    }
};

void solve(Model &model);
