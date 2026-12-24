#include "model.hpp"
#include <omp.h>
#include <cstdlib>

void solve(Model &m) {
    const int w = m.width;
    // Leave scheduling room for the UI. An explicit OpenMP setting wins.
    int limit = std::getenv("OMP_NUM_THREADS") ? omp_get_max_threads() : 12;
    const int threads = PARALLEL ? std::min(limit, omp_get_num_procs()) : 1;
    omp_set_dynamic(0);
    #pragma omp parallel num_threads(threads) if(threads > 1)
    {
        #pragma omp single
        std::fprintf(stderr, "{\"threads\":%d}\n", omp_get_num_threads());
        for (int step = 1; step <= m.steps; ++step) {
            const float *src = (step % 2 ? m.a : m.b).data();
            float *dst = (step % 2 ? m.b : m.a).data();
            #pragma omp for schedule(static)
            for (int y = 1; y < m.height - 1; ++y) {
                #pragma omp simd
                for (int x = 1; x < w - 1; ++x) {
                    int i = y * w + x;
                    float sum = (src[i-w] + src[i+w]) + (src[i-1] + src[i+1]);
                    dst[i] = m.fixed[i] ? src[i] : src[i] * 0.5f + sum * 0.125f;
                }
            }
            if (step % (m.steps / 16) == 0) {
                #pragma omp single
                m.snapshot(step, dst);
            }
        }
    }
}
