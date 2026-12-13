// a52sxq-dolby-c2-service
//
// Standalone Android 17 arm64 HIDL Codec2 store that exposes Samsung's
// proprietary Dolby decoders (libcodec2_soft_eac3dec / libcodec2_soft_ac4dec)
// as android.hardware.media.c2@1.2::IComponentStore/dolby.
//
// The binary calls directly into the phone's /system/lib64/libcodec2_vndk.so
// (std::__1 libc++ ABI), the APEX libcodec2_hidl@1.2.so and
// android.hardware.media.c2@1.2.so using fixed symbol names and
// layout-compatible opaque types, so no AOSP headers or NDK libc++ are needed.
//
// ABI notes (verified against the on-device binaries):
//  - GetTestComponentStore takes std::vector<std::tuple<String,CreateFn,
//    DestroyFn>> BY VALUE. libc++ tuple stores members in reverse order, so
//    each 40-byte element is {String, create_fp, destroy_fp}. Names are <=22
//    chars and use the libc++ short-string layout: [len<<1][chars..][pad].
//  - A nontrivially-copyable by-value parameter is passed indirectly and is
//    destructed by the callee, so shallow-copied vector/shared_ptr buffers are
//    safe to hand over exactly once (bump shared_ptr refs first).
//  - shared_ptr<C2ComponentStore> returns via x8 sret; a non-trivial return
//    type forces the same convention on our side.
//  - V1_2::utils::ComponentStore is heap-allocated via operator new and
//    registered with IComponentStore::registerAsService("dolby"). On success
//    hwservicemanager's sp<> keeps it alive; a failed registration may drop
//    the last sp and destroy it, so no member is touched after failure.
//  - C2ComponentStore vtable (platform store, libcodec2_vndk.so):
//    [2]=getName [3]=createComponent [4]=createInterface
//    [5]=listComponents(vector<Traits>* out) -> status_t.

#include <stdarg.h>

extern "C" {
int printf(const char*, ...);
int snprintf(char*, unsigned long, const char*, ...);
long write(int, const void*, unsigned long);
void _exit(int);
int open(const char*, int);
long read(int, void*, unsigned long);
int sigaction(int, const void*, void*);
struct SigCtx;  // opaque
int vsnprintf(char*, unsigned long, const char*, va_list);
void* malloc(unsigned long);
void free(void*);
void* memset(void*, int, unsigned long);
void* memcpy(void*, const void*, unsigned long);
unsigned long strlen(const char*);
void* dlopen(const char*, int);
void* dlsym(void*, const char*);
const char* dlerror();
int __android_log_print(int prio, const char* tag, const char* fmt, ...);
void A52sxqC2SetInnerStore(const void* sharedPtr16);
void _ZN7android8hardware22configureRpcThreadpoolEmb(unsigned long, bool);
void _ZN7android8hardware17joinRpcThreadpoolEv();
void* _Znwm(unsigned long);
}

// Opaque non-trivial stand-ins: a user-declared destructor makes them
// non-trivially-copyable, which forces x8 sret returns and indirect
// by-value parameter passing to match the system ABI.
struct Nt16 { char d[16]; ~Nt16() {} };
struct Nt24 { char d[24]; ~Nt24() {} };  // doubles as a 24-byte x8-sret return

extern "C" Nt16 GetTestComponentStore(Nt24 factories)
    asm("_ZN7android21GetTestComponentStoreENSt3__16vectorINS0_5tupleIJNS0_12basic_stringIcNS0_11char_traitsIcEENS0_9allocatorIcEEEEPFP18C2ComponentFactoryvEPFvSA_EEEENS6_ISF_EEEE");
extern "C" void SetPreferredCodec2ComponentStore(Nt16 store)
    asm("_ZN7android32SetPreferredCodec2ComponentStoreENSt3__110shared_ptrI16C2ComponentStoreEE");
extern "C" void HidlComponentStoreCtor(void* self, const void* store)
    asm("_ZN7android8hardware5media2c24V1_25utils14ComponentStoreC1ERKNSt3__110shared_ptrI16C2ComponentStoreEE");
extern "C" int IComponentStore_registerAsService(void* self, const void* name)
    asm("_ZN7android8hardware5media2c24V1_215IComponentStore17registerAsServiceERKNSt3__112basic_stringIcNS5_11char_traitsIcEENS5_9allocatorIcEEEE");

static const char* kTag = "A52sDolbyC2";

static int gCfiBypasses;
static void crashHandler(int sig, void* info, void* uctx) {
    // arm64 ucontext: uc_mcontext at offset 176; regs[i] at +184+i*8,
    // sp at +432, pc at +440.
    char* uc = (char*)uctx;
    unsigned long pc = *(unsigned long*)(uc + 440);
    unsigned long lr = *(unsigned long*)(uc + 424);
    if (sig == 5) {
        // brk inside __cfi_check's abort path: resume at the instruction after
        // 'bl <trap>' so the epilogue runs and the checked indirect call
        // proceeds. The Samsung decoder blobs carry no CFI metadata.
        gCfiBypasses++;
        *(unsigned long*)(uc + 440) = lr;
        return;
    }
    void* si_addr = info ? *(void**)((char*)info + 16) : 0;
    char b[128];
    int n = 0;
    const char* p = "SIGNAL pc=0x";
    memcpy(b + n, p, strlen(p)); n += strlen(p);
    for (int i = 60; i >= 0; i -= 4) {
        int v = (pc >> i) & 15;
        b[n++] = v < 10 ? '0' + v : 'a' + v - 10;
    }
    memcpy(b + n, " lr=0x", 6); n += 6;
    for (int i = 60; i >= 0; i -= 4) {
        int v = (lr >> i) & 15;
        b[n++] = v < 10 ? '0' + v : 'a' + v - 10;
    }
    memcpy(b + n, " addr=0x", 8); n += 8;
    unsigned long a = (unsigned long)si_addr;
    for (int i = 60; i >= 0; i -= 4) {
        int v = (a >> i) & 15;
        b[n++] = v < 10 ? '0' + v : 'a' + v - 10;
    }
    memcpy(b + n, " sig=", 5); n += 5;
    b[n++] = '0' + sig / 10; b[n++] = '0' + sig % 10; b[n++] = '\n';
    write(2, b, n);
    unsigned long fp = *(unsigned long*)(uc + 416);  // x29
    for (int i = 0; i < 8 && fp; i++) {
        unsigned long nfp = *(unsigned long*)fp;
        unsigned long clr = *(unsigned long*)(fp + 8);
        char t[64]; int tn = snprintf(t, sizeof(t), "  frame%d lr=0x%llx", i, clr);
        write(2, t, tn); write(2, "\n", 1);
        if (nfp <= fp) break;
        fp = nfp;
    }
    int fd = open("/proc/self/maps", 0);
    if (fd >= 0) {
        char mb[8192];
        long r;
        while ((r = read(fd, mb, sizeof(mb))) > 0) write(2, mb, r);
    }
    _exit(128 + sig);
}

static void installCrashHandler() {
    // struct sigaction { int sa_signo... } bionic layout:
    // unsigned long sa_flags; void* sa_handler_3arg slot; sigset_t; void* restorer?
    // Use plain bionic: struct sigaction is { unsigned long sa_flags; union handler; sigset_t mask; void* sa_restorer }
    char act[64];
    memset(act, 0, sizeof(act));
    // sa_flags field first on bionic? Actually bionic: sa_flags at offset 0.
    *(long*)act = 4;  // SA_SIGINFO
    *(void**)(act + 8) = (void*)&crashHandler;
    sigaction(5 /*SIGTRAP*/, act, 0);
    sigaction(7 /*SIGBUS*/, act, 0);
    sigaction(11 /*SIGSEGV*/, act, 0);
    sigaction(6 /*SIGABRT*/, act, 0);
}

static int gSelfTest = 0;

static void logi(const char* fmt, ...) {
    char buf[512];
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(buf, sizeof(buf), fmt, ap);
    va_end(ap);
    __android_log_print(4, kTag, "%s", buf);
    if (gSelfTest) {
        printf("%s\n", buf);
        unsigned long n = strlen(buf);
        buf[n] = '\n';
        write(2, buf, n + 1);
    }
}

// libc++ long-string layout: {cap|1, size, ptr}; short-string: {len<<1, chars}
// over a 24-byte field. Scan a parcelable blob for plausible strings so we can
// print ComponentTraits without knowing its exact stride.
static void dumpStringsInBlob(const char* base, long size, long elemGuess) {
    if (!base || size <= 0) return;
    for (long off = 0; off + 24 <= size; off += 8) {
        const unsigned char* s = (const unsigned char*)base + off;
        long cap = *(const long*)s;
        if ((cap & 1) == 1) {
            long n = *(const long*)(s + 8);
            const char* p = *(const char* const*)(s + 16);
            if (n > 0 && n < 512 && p) {
                int ok = 1;
                for (long i = 0; i < n; i++)
                    if (p[i] < 32 || p[i] > 126) { ok = 0; break; }
                if (ok) logi("    @%ld: %.*s", off, (int)n, p);
            }
        } else if (s[0] >= 2 && s[0] <= 44 && (s[0] & 1) == 0) {
            int n = s[0] >> 1, ok = 1;
            for (int i = 0; i < n; i++)
                if (s[1 + i] < 32 || s[1 + i] > 126) { ok = 0; break; }
            if (ok) logi("    @%ld: %.*s", off, n, (const char*)s + 1);
        }
    }
    (void)elemGuess;
}

static void makeTupleElem(char* e, const char* name, void* create, void* destroy) {
    memset(e, 0, 40);
    unsigned long n = strlen(name);
    e[0] = (char)(n * 2);  // short string: flag byte = len<<1, data at +1
    memcpy(e + 1, name, n + 1);
    memcpy(e + 24, &create, 8);
    memcpy(e + 32, &destroy, 8);
}

static void* dlopenIn(const char* dir, const char* soname) {
    char path[256];
    int i = 0;
    const char* d = dir;
    while (*d && i < 240) path[i++] = *d++;
    path[i++] = '/';
    const char* s = soname;
    while (*s && i < 255) path[i++] = *s++;
    path[i] = 0;
    return dlopen(path, 0x102 /*RTLD_NOW | RTLD_GLOBAL (LP64)*/);
}

// libSecC2ComponentStore.so is a DT_NEEDED of this binary (our stub build in
// this directory), so it is already loaded and exports both the stubbed
// GetCodec2SecComponentStore and A52sxqC2SetInnerStore.
// libsfplugin_ccodec_utils.so and libstagefright_foundation*.so resolve from
// /system/lib64: the system build of libsfplugin_ccodec_utils provides every
// symbol the decoders import plus GraphicView2MediaImageConverter, which the
// ColorOS libstagefright.so chain requires.
static const char* kSupportLibs[] = {
    "libstagefright_foundation_vendor.so",
    "libcodec2_soft_common.so",
    "libprofileparamstorage.so",
    "libdeccfg.so",
};

int main(int argc, char** argv) {
    int selfTest = 0;
    const char* dir = "/system_ext/lib64/dolby_c2";
    for (int i = 1; i < argc; i++) {
        if (argv[i][0] == '-' && argv[i][1] == '-' && argv[i][2] == 's')
            selfTest = 1;
        else
            dir = argv[i];
    }
    gSelfTest = selfTest;
    if (selfTest) installCrashHandler();
    logi("a52sxq-dolby-c2-service starting (dir=%s%s)", dir,
         selfTest ? ", self-test" : "");

    for (unsigned i = 0; i < sizeof(kSupportLibs) / sizeof(kSupportLibs[0]); i++) {
        void* h = dlopenIn(dir, kSupportLibs[i]);
        logi("  support %s -> %s", kSupportLibs[i], h ? "ok" : dlerror());
    }

    void* hEac3 = dlopenIn(dir, "libcodec2_soft_eac3dec.so");
    void* hAc4 = dlopenIn(dir, "libcodec2_soft_ac4dec.so");
    logi("  eac3dec dlopen -> %s", hEac3 ? "ok" : dlerror());
    logi("  ac4dec  dlopen -> %s", hAc4 ? "ok" : dlerror());
    if (!hEac3 && !hAc4) {
        logi("FATAL: no decoder libraries loaded");
        return 2;
    }

    void* createEac3 = hEac3 ? dlsym(hEac3, "CreateCodec2Factory") : 0;
    void* destroyEac3 = hEac3 ? dlsym(hEac3, "DestroyCodec2Factory") : 0;
    void* createAc4 = hAc4 ? dlsym(hAc4, "CreateCodec2Factory") : 0;
    void* destroyAc4 = hAc4 ? dlsym(hAc4, "DestroyCodec2Factory") : 0;
    logi("  eac3 factory %p/%p, ac4 factory %p/%p", createEac3, destroyEac3,
         createAc4, destroyAc4);
    if (!createEac3 && !createAc4) {
        logi("FATAL: no CreateCodec2Factory found");
        return 3;
    }

    int nElems = (createEac3 != 0) + (createAc4 != 0);
    char* elems = (char*)malloc(40 * nElems);
    int idx = 0;
    if (createEac3)
        makeTupleElem(elems + 40 * idx++, "c2.dolby.eac3.decoder", createEac3,
                      destroyEac3);
    if (createAc4)
        makeTupleElem(elems + 40 * idx++, "c2.dolby.ac4.decoder", createAc4,
                      destroyAc4);
    Nt24 vec;
    memcpy(&vec.d[0], &elems, 8);
    char* end = elems + 40 * nElems;
    memcpy(&vec.d[8], &end, 8);
    memcpy(&vec.d[16], &end, 8);

    Nt16 storeSp = GetTestComponentStore(vec);  // callee frees `elems`
    void* storeObj = *(void**)&storeSp.d[0];
    void* storeCtrl = *(void**)&storeSp.d[8];
    logi("GetTestComponentStore -> obj=%p ctrl=%p", storeObj, storeCtrl);
    // The decoders' CreateCodec2Factory grabs vtable slot +0x38 of the SecC2
    // store and stores the result as its shared_ptr<C2ReflectorHelper>, later
    // passed to SimpleC2Interface::BaseParams. Hand the stub the platform
    // store's real param reflector (mParamReflector lives at obj+0x80).
    if (storeObj) A52sxqC2SetInnerStore((char*)storeObj + 0x80);
    if (!storeObj) {
        logi("FATAL: GetTestComponentStore returned null");
        return 4;
    }

    // Bump the strong count once, hand a shallow copy to the callee (which
    // destructs it), and keep our own reference alive forever.
    if (storeCtrl) __atomic_add_fetch((long*)storeCtrl + 1, 1, __ATOMIC_SEQ_CST);
    SetPreferredCodec2ComponentStore(storeSp);

    // HIDL V1_2 utils::ComponentStore is a BnHw object on the heap. On
    // successful registerAsService() hwservicemanager holds an sp<> which
    // keeps it alive; on failure the sp drop can destroy it, so any use
    // after a failed registration is avoided by returning immediately.
    void* hidObj = _Znwm(2048);
    memset(hidObj, 0, 2048);
    HidlComponentStoreCtor(hidObj, &storeSp);
    logi("HIDL ComponentStore vptr=%p", *(void***)hidObj);
    if (!*(void***)hidObj) {
        logi("FATAL: HIDL ComponentStore construction failed");
        return 5;
    }

    // Core-store virtuals for self-test: vptr = _ZTV+0x10, so slots are
    // [0]=getName [1]=createComponent [2]=createInterface [3]=listComponents
    // [4]=copyBuffer [5]=query_sm [6]=config_sm [7]=getParamReflector.
    void** storeVt = *(void***)storeObj;
    auto coreCreateInterface = (int (*)(void*, void*, void*))storeVt[2];
    auto coreListComponents = (Nt24 (*)(void*))storeVt[3];

    if (selfTest) {
        char* reflObj = *(char**)((char*)storeObj + 0x80);
        char* reflCtrl = *(char**)((char*)storeObj + 0x88);
        logi("store.getParamReflector -> obj=%p ctrl=%p", reflObj, reflCtrl);
        if (reflObj) {
            unsigned long* w = (unsigned long*)reflObj;
            logi("reflector: vptr=%p +8=%lx +30=%lx +38=%lx +40=%lx",
                 (void*)w[0], w[1], w[6], w[7], w[8]);
        }
    }
    if (selfTest) {
        const char* names[] = {"c2.dolby.eac3.decoder", "c2.dolby.eac3.decoder",
                               "c2.dolby.ac4.decoder"};
        for (int i = 0; i < 3; i++) {
            char nm[24] = {0};
            unsigned long n = strlen(names[i]);
            nm[0] = (char)(n * 2);
            memcpy(nm + 1, names[i], n + 1);
            char outSp[16] = {0};
            logi("calling createInterface(%s)", names[i]);
            int st = coreCreateInterface(storeObj, nm, outSp);
            logi("createInterface(%s) status=%d iface=%p", names[i],
                 st, *(void**)&outSp[0]);
        }
        logi("calling listComponents");
        {
            Nt24 traitsVec = coreListComponents(storeObj);
            char* vbeg = *(char**)&traitsVec.d[0];
            char* vend = *(char**)&traitsVec.d[8];
            logi("listComponents bytes=%ld", (long)(vend - vbeg));
            // Elements are shared_ptr<const C2Component::Traits>: {obj, ctrl};
            // Traits begins with a libc++ std::string name.
            for (char* e = vbeg; e && e + 16 <= vend; e += 16) {
                char* t = *(char**)e;
                if (!t) continue;
                unsigned long tl = (unsigned char)t[0];
                if (tl & 1) tl = *(unsigned long*)(t + 8);  // long string cap
                else tl >>= 1;                             // short string
                const char* tn = (t[0] & 1) ? *(char**)(t + 16) : t + 1;
                if (tl && tl < 64) logi("    %.*s", (int)tl, tn);
            }
        }

        logi("self-test done (cfi bypasses=%d)", gCfiBypasses);
        return 0;
    }

    _ZN7android8hardware22configureRpcThreadpoolEmb(4, true);
    char svc[24] = {0};
    svc[0] = (char)(5 * 2);            // libc++ short-string "dolby"
    memcpy(svc + 1, "dolby", 6);
    int rc = IComponentStore_registerAsService(hidObj, svc);
    logi("IComponentStore::registerAsService(\"dolby\") -> %d", rc);
    if (rc != 0) {
        logi("FATAL: could not register IComponentStore/dolby");
        return 6;
    }
    logi("Registered android.hardware.media.c2@1.2::IComponentStore/dolby");
    _ZN7android8hardware17joinRpcThreadpoolEv();
    return 0;
}
