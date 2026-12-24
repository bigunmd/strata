// Bounded functional checks. The parent supplies only a disposable marker path.
#define _GNU_SOURCE
#include <assert.h>
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <sched.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/resource.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <unistd.h>

static pthread_mutex_t gate = PTHREAD_MUTEX_INITIALIZER;

static void *wait_for_release(void *unused) {
    (void)unused;
    pthread_mutex_lock(&gate);
    pthread_mutex_unlock(&gate);
    return NULL;
}

static void check_limits(void) {
    struct rlimit limit;
    assert(!getrlimit(RLIMIT_CPU, &limit) && limit.rlim_max == 60);
    assert(!getrlimit(RLIMIT_CORE, &limit) && !limit.rlim_max);
    assert(!getrlimit(RLIMIT_FSIZE, &limit) && !limit.rlim_max);
    assert(!getrlimit(RLIMIT_NOFILE, &limit) && limit.rlim_max == 128);
    assert(!getrlimit(RLIMIT_AS, &limit) && limit.rlim_max == 512UL * 1024 * 1024);
    assert(mmap(NULL, limit.rlim_max + 4096, PROT_NONE, MAP_PRIVATE | MAP_ANONYMOUS,
                -1, 0) == MAP_FAILED && errno == ENOMEM);
    cpu_set_t cores;
    assert(!sched_getaffinity(0, sizeof(cores), &cores) && CPU_COUNT(&cores) <= 8);

    pthread_t threads[33];
    pthread_mutex_lock(&gate);
    int n = 0;
    while (n < 33 && pthread_create(&threads[n], NULL, wait_for_release, NULL) == 0)
        n++;
    assert(n >= 1 && n < 32);
    pthread_mutex_unlock(&gate);
    for (int i = 0; i < n; i++)
        pthread_join(threads[i], NULL);
    printf("threads=%d\n", n);
}

int main(void) {
    char input[1024];
    assert(fgets(input, sizeof(input), stdin));
    input[strcspn(input, "\n")] = 0;
    if (!strcmp(input, "sleep")) {
        fputs("{}\n", stderr);
        sleep(3);
        return 0;
    }
    if (!strcmp(input, "stdout") || !strcmp(input, "stderr")) {
        char data[4096] = {0};
        for (int i = 0; i < 1025; i++)
            fwrite(data, sizeof(data), 1, !strcmp(input, "stdout") ? stdout : stderr);
        return 0;
    }
    if (!strcmp(input, "events")) {
        for (int i = 0; i < 129; i++)
            fputs("{}\n", stderr);
        return 0;
    }
    assert(!getenv("STRATA_MARKER") && !getenv("HOME") && !getenv("STRATA_PROFILE"));
    struct stat info;
    for (int i = 3; i < 128; ++i)
        assert(fstat(i, &info) == -1 && errno == EBADF);
    assert(open(input, O_RDONLY) == -1 && errno == ENOENT);
    const char *hidden[] = {"/home", "/mnt", "/proc", "/sys", "/run", "/dev", "/tmp", NULL};
    for (int i = 0; hidden[i]; ++i)
        assert(access(hidden[i], F_OK) == -1 && errno == ENOENT);
    assert(open("/scratch", O_CREAT | O_RDWR, 0600) == -1 && errno == EROFS);
    assert(socket(AF_INET, SOCK_STREAM, 0) == -1 && errno == EPERM);
    assert(socket(AF_INET6, SOCK_STREAM, 0) == -1 && errno == EPERM);
    assert(socket(AF_UNIX, SOCK_STREAM, 0) == -1 && errno == EPERM);
    assert(getpid() == 2);
    pid_t child = fork();
    if (child == 0)
        _exit(1);
    assert(child == -1 && errno == EPERM);
    check_limits();
    puts("isolated");
}
