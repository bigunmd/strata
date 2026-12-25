// Private key operations are linked only into the developer CLI.
#include <openssl/evp.h>
#include <openssl/rand.h>
#include <openssl/core_names.h>
#include <openssl/params.h>

namespace sdk {
using Key = std::unique_ptr<EVP_PKEY, decltype(&EVP_PKEY_free)>;
static Key derive(string seed, bool ml) {
    check(seed.size() == 32, "Invalid key size.");
    if (!ml)
        return Key(EVP_PKEY_new_raw_private_key_ex(nullptr, "ED25519", nullptr,
                                                   reinterpret_cast<unsigned char *>(seed.data()), 32),
                   EVP_PKEY_free);
    std::unique_ptr<EVP_PKEY_CTX, decltype(&EVP_PKEY_CTX_free)> ctx(
        EVP_PKEY_CTX_new_from_name(nullptr, "ML-DSA-65", nullptr), EVP_PKEY_CTX_free);
    OSSL_PARAM params[] = {
        OSSL_PARAM_construct_octet_string(OSSL_PKEY_PARAM_ML_DSA_SEED, seed.data(), seed.size()),
        OSSL_PARAM_construct_end()};
    EVP_PKEY *key = nullptr;
    check(ctx && EVP_PKEY_fromdata_init(ctx.get()) == 1 &&
              EVP_PKEY_fromdata(ctx.get(), &key, EVP_PKEY_KEYPAIR, params) == 1,
          "Cannot load ML-DSA signing key.");
    return Key(key, EVP_PKEY_free);
}

struct Signer {
    Key ed, ml;
    explicit Signer(const string &bytes)
        : ed(derive(bytes.substr(0, 32), false)),
          ml(bytes.size() == 32 ? Key(nullptr, EVP_PKEY_free) : derive(bytes.substr(32), true)) {
        check(ed && (bytes.size() == 32 || ml), "Could not load signing keys.");
    }
    static string create(size_t n) {
        string seed(n, 0);
        check(RAND_priv_bytes(reinterpret_cast<unsigned char *>(seed.data()), n) == 1,
              "Random generator unavailable.");
        return seed;
    }
    static Signer load(const fs::path &file) {
        struct stat st {};
        check(!lstat(file.c_str(), &st) && S_ISREG(st.st_mode) && !(st.st_mode & 077) &&
                  st.st_uid == getuid() && st.st_nlink == 1 && (st.st_size == 32 || st.st_size == 64),
              "Expected an owner-only signing key.", "TRUST");
        return Signer(read_file(file, 64));
    }
    string public_bytes() const {
        string result;
        for (auto *key : {ed.get(), ml.get()})
            if (key) {
                size_t size = key == ed.get() ? 32 : 1952;
                string raw(size, 0);
                check(EVP_PKEY_get_raw_public_key(key, reinterpret_cast<unsigned char *>(raw.data()), &size) ==
                              1 &&
                          raw.size() == size,
                      "Cannot export verification key.");
                result += raw;
            }
        return result;
    }
    string sign(const string &message) const {
        string signatures;
        for (auto *key : {ed.get(), ml.get()})
            if (key) {
                std::unique_ptr<EVP_MD_CTX, decltype(&EVP_MD_CTX_free)> ctx(EVP_MD_CTX_new(), EVP_MD_CTX_free);
                size_t length = key == ed.get() ? 64 : 3309;
                string signature(length, 0);
                check(ctx &&
                          EVP_DigestSignInit_ex(ctx.get(), nullptr, nullptr, nullptr, nullptr, key, nullptr) ==
                              1 &&
                          EVP_DigestSign(ctx.get(), reinterpret_cast<unsigned char *>(signature.data()),
                                         &length, reinterpret_cast<const unsigned char *>(message.data()),
                                         message.size()) == 1 &&
                          length == signature.size(),
                      "Signing failed.");
                signatures += signature;
            }
        return signatures;
    }
    Package seal(const string &body, const string &trust) const {
        string prefix("STRATA\0\1", 8);
        if (ml) {
            check(trust.size() >= 1984 + 9 + 1984 + 3373 &&
                      trust.substr(trust.size() - 3373 - 1984, 1984) == public_bytes(),
                  "Release signing key mismatch.", "TRUST");
            prefix[7] = 2;
            prefix += trust.substr(1984);
        } else
            check(trust == public_bytes(), "Signing key mismatch.", "TRUST");
        return verify(prefix + sign(prefix + body) + body, trust);
    }
};

static string issue(fs::path home, fs::path authority, const string &previous) {
    check(!fs::exists(home) && !fs::is_symlink(authority), "Choose a fresh home and a separate authority.");
    if (previous.empty()) exclusive(authority, Signer::create(64));
    auto root = Signer::load(authority);
    check(bool(root.ml), "Expected a dual signing authority.");
    auto anchor = root.public_bytes();
    string history;
    if (!previous.empty()) {
        check(previous.starts_with(anchor), "Different signing authority.");
        transition_key(previous, string(8, 0) + previous.substr(1984));
        history = previous.substr(1984 + 9, previous.size() - 1984 - 9 - 3373);
    }
    size_t generation = history.size() / 1984 + 1;
    check(generation <= 32, "Release key history full.");
    auto seed = Signer::create(64);
    string message = "STRKEYS2" + string(1, char(generation)) + history + Signer(seed).public_bytes();
    string trust = anchor + message + root.sign(message);
    check(fs::create_directories(home), "Cannot create signing home.");
    exclusive(home / "private.key", seed);
    exclusive(home / "publisher/trust/local.pub", trust);
    return trust;
}
} // namespace sdk
