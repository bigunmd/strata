#include "model.hpp"
#include <cstdint>
#include <dlfcn.h>

// Keep CUDA optional at build time. Only this executable loads the driver.
// The process owns one context and exits immediately after returning the field.
namespace {
using Ptr = std::uint64_t;
using Handle = void *;
void *driver;

template<class... Args>
void call(const char *name, Args... args) {
    auto fn = reinterpret_cast<int (*)(Args...)>(dlsym(driver, name));
    if (!fn) throw std::runtime_error(std::string("Missing CUDA function: ") + name);
    int status = fn(args...);
    if (status) {
        const char *message = nullptr;
        auto describe = reinterpret_cast<int (*)(int, const char **)>(dlsym(driver, "cuGetErrorString"));
        if (describe) describe(status, &message);
        throw std::runtime_error(std::string(name) + ": " +
                                 (message ? message : std::to_string(status)));
    }
}

const char ptx[] =
#include "step.inc"
;
}

void solve(Model &m) {
    driver = dlopen("libcuda.so.1", RTLD_NOW);
    if (!driver) throw std::runtime_error("CUDA driver unavailable (libcuda.so.1).");
    call("cuInit", 0u);
    int device;
    call("cuDeviceGet", &device, 0);
    char name[128]{};
    call("cuDeviceGetName", name, 128, device);
    Handle context, module, kernel;
    call("cuDevicePrimaryCtxRetain", &context, device);
    call("cuCtxSetCurrent", context);
    char errors[4096]{};
    int options[] = {5, 6}; // CU_JIT_ERROR_LOG_BUFFER, CU_JIT_ERROR_LOG_BUFFER_SIZE_BYTES
    void *values[] = {errors, reinterpret_cast<void *>(sizeof(errors))};
    try {
        call("cuModuleLoadDataEx", &module, ptx, 2u, options, values);
    } catch (const std::exception &error) {
        throw std::runtime_error(std::string(error.what()) + " " + errors);
    }
    call("cuModuleGetFunction", &kernel, module, "diffuse");
    std::fprintf(stderr, "{\"device\":\"%s\"}\n", name);

    auto bytes = m.a.size() * sizeof(float);
    Ptr a, b, mask;
    call("cuMemAlloc_v2", &a, bytes);
    call("cuMemAlloc_v2", &b, bytes);
    call("cuMemAlloc_v2", &mask, m.fixed.size());
    call("cuMemcpyHtoD_v2", a, m.a.data(), bytes);
    call("cuMemcpyHtoD_v2", b, m.b.data(), bytes);
    call("cuMemcpyHtoD_v2", mask, m.fixed.data(), m.fixed.size());

    // Width is a multiple of 128 and height is width / 2. No partial blocks.
    unsigned blocks = m.a.size() / 256;
    void *args[] = {&a, &b, &mask, &m.width};
    for (int step = 1; step <= m.steps; ++step) {
        call("cuLaunchKernel", kernel, blocks, 1u, 1u, 256u, 1u, 1u, 0u,
             Handle{}, args, static_cast<void **>(nullptr));
        std::swap(a, b);
        if (step % (m.steps / 16) == 0) {
            call("cuMemcpyDtoH_v2", m.a.data(), a, bytes);
            m.snapshot(step, m.a.data());
        }
    }
    call("cuCtxSynchronize");
    for (Ptr buffer : {a, b, mask}) call("cuMemFree_v2", buffer);
    call("cuModuleUnload", module);
    call("cuDevicePrimaryCtxRelease_v2", device);
}
