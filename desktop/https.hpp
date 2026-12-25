// Included in packages.cpp. Only the host's signed channel or native dialog supplies a URL.
bool valid_url(const string &url) {
    if (url.size() > 1024 || !url.starts_with("https://") || !url.ends_with(".strata")) return false;
    auto slash = url.find('/', 8);
    auto host = url.substr(8, slash - 8);
    if (slash == string::npos || host.size() > 253 || host.find('.') == string::npos || host.ends_with('.'))
        return false;
    std::istringstream labels(host);
    string token;
    while (std::getline(labels, token, '.'))
        if (token.empty() || token.size() > 63 || token.front() == '-' || token.back() == '-' ||
            token.find_first_not_of("abcdefghijklmnopqrstuvwxyz0123456789-") != string::npos)
            return false;
    if (host.find_first_not_of("abcdefghijklmnopqrstuvwxyz", host.rfind('.') + 1) != string::npos) return false;
    std::istringstream path(url.substr(slash + 1));
    while (std::getline(path, token, '/'))
        if (token.empty() || token == "." || token == ".." ||
            token.find_first_not_of("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_.") !=
                string::npos)
            return false;
    return true;
}

static bool public_ip(uint32_t address) {
    uint32_t a = address >> 24, b = address >> 16, c = address >> 8;
    return a && a < 224 && a != 10 && a != 127 && (b < 0x6440 || b >= 0x6480) && b != 0xa9fe &&
           (b < 0xac10 || b >= 0xac20) && b != 0xc0a8 && c != 0xc00000 && c != 0xc00002 && c != 0xc05863 &&
           b != 0xc612 && b != 0xc613 && c != 0xc63364 && c != 0xcb0071;
}

static int connect_host(const string &host) {
    addrinfo hints{}, *head = nullptr;
    hints.ai_family = AF_INET;
    hints.ai_socktype = SOCK_STREAM;
    require(!getaddrinfo(host.c_str(), "443", &hints, &head), "Cannot resolve the release host.");
    std::unique_ptr<addrinfo, decltype(&freeaddrinfo)> list(head, freeaddrinfo);
    for (auto *p = head; p; p = p->ai_next)
        require(public_ip(ntohl(reinterpret_cast<sockaddr_in *>(p->ai_addr)->sin_addr.s_addr)),
                "Release hosts must have public IPv4 addresses.");
    int attempts = 0;
    for (auto *p = head; p && attempts++ < 4; p = p->ai_next) {
        int fd = socket(AF_INET, SOCK_STREAM | SOCK_CLOEXEC, 0);
        timeval timeout{5, 0};
        if (fd >= 0 && !setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &timeout, sizeof timeout) &&
            !setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &timeout, sizeof timeout) &&
            !connect(fd, p->ai_addr, p->ai_addrlen))
            return fd;
        if (fd >= 0) close(fd);
    }
    throw std::runtime_error("Cannot connect to the release host.");
}

static size_t response_length(const string &headers) {
    std::istringstream lines(headers);
    string line;
    require(bool(std::getline(lines, line)) &&
                (line.starts_with("HTTP/1.1 200 ") || line.starts_with("HTTP/1.0 200 ")),
            "Expected HTTP 200. Redirects are disabled.");
    unsigned size = 0;
    while (std::getline(lines, line)) {
        auto colon = line.find(':');
        require(colon != string::npos && colon && line.ends_with('\r') && line.find_first_of(" \t\r") > colon,
                "Malformed HTTP header.");
        auto name = line.substr(0, colon);
        for (auto &ch : name)
            ch = g_ascii_tolower(ch);
        require(name != "transfer-encoding" && name != "content-encoding",
                "Expected uncompressed package bytes.");
        if (name != "content-length") continue;
        auto first = line.find_first_not_of(" \t", colon + 1);
        auto n = line.substr(first, line.size() - first - 1);
        require(!size && !n.empty() && n.size() <= 8 && n.find_first_not_of("0123456789") == string::npos &&
                    (size = std::stoul(n)) && size <= 32 * 1024 * 1024,
                "Invalid package length.");
    }
    require(size, "Missing package length.");
    return size;
}

Download download(const string &url, bool strict) {
    require(valid_url(url), "Choose a direct https://host/path/app.strata link without a query or port.");
    auto path = url.find('/', 8);
    string host = url.substr(8, path - 8);
    struct Socket {
        int fd;
        ~Socket() { close(fd); }
    } sock{connect_host(host)};
    std::unique_ptr<SSL_CTX, decltype(&SSL_CTX_free)> ctx(SSL_CTX_new(TLS_client_method()), SSL_CTX_free);
    require(ctx && SSL_CTX_set_min_proto_version(ctx.get(), TLS1_3_VERSION) &&
                SSL_CTX_load_verify_locations(ctx.get(), "/etc/ssl/certs/ca-certificates.crt", nullptr) &&
                SSL_CTX_set1_groups_list(ctx.get(),
                                         strict ? "X25519MLKEM768" : "*X25519MLKEM768:*X25519:P-256:P-384"),
            "Cannot initialize TLS.");
    SSL_CTX_set_verify(ctx.get(), SSL_VERIFY_PEER, nullptr);
    std::unique_ptr<SSL, decltype(&SSL_free)> tls(SSL_new(ctx.get()), SSL_free);
    auto *s = tls.get();
    require(s && SSL_set_fd(s, sock.fd) && SSL_set_tlsext_host_name(s, host.c_str()) &&
                SSL_set1_host(s, host.c_str()) && SSL_connect(s) == 1 && SSL_get_verify_result(s) == X509_V_OK,
            "Could not verify TLS 1.3 and the release hostname.");
    auto group = SSL_get0_group_name(s);
    require(group && (!strict || string(group) == "X25519MLKEM768"), "Hybrid TLS required.");
    string request = "GET " + url.substr(path) + " HTTP/1.1\r\nHost: " + host +
                     "\r\nUser-Agent: Strata/1\r\nAccept-Encoding: identity\r\nConnection: close\r\n\r\n";
    require(SSL_write(s, request.data(), int(request.size())) == int(request.size()),
            "Failed to request the package.");
    auto deadline = g_get_monotonic_time() + 30 * G_TIME_SPAN_SECOND;
    string data;
    size_t size = 0;
    while (!size || data.size() < size) {
        char buffer[16384];
        require(g_get_monotonic_time() < deadline, "Release request timed out.");
        int n = SSL_read(s, buffer, sizeof buffer);
        require(n > 0, "Incomplete package download.");
        data.append(buffer, n);
        if (!size) {
            auto pos = data.find("\r\n\r\n");
            require(data.size() <= 65536, "HTTP headers too large.");
            if (pos == string::npos) continue;
            size = response_length(data.substr(0, pos + 2));
            data.erase(0, pos + 4);
        }
    }
    require(data.size() == size, "Unexpected response length.");
    return {std::move(data), string(SSL_get_version(s)) + "  /  " + group};
}
