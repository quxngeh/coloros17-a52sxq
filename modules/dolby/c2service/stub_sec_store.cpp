// Stub replacement for Samsung's libSecC2ComponentStore.so.
//
// The real library drags the entire Android 14 HIDL media stack; the decoder
// blobs (libcodec2_soft_eac3dec/ac4dec) import exactly one symbol from it:
// android::GetCodec2SecComponentStore(). CreateCodec2Factory calls it, gets a
// shared_ptr<SecC2ComponentStore> (x8 sret, 16 bytes), dereferences the object
// and calls its vtable slot +0x38, expecting a shared_ptr<C2ReflectorHelper>
// which the interface ctor passes to SimpleC2Interface::BaseParams.
//
// This stub returns a fake object whose vtable slot +0x38 hands back the
// preferred Codec2 component store supplied by the host binary through
// A52sxqC2SetInnerStore(). The outer shared_ptr carries a null control block
// on purpose: the caller only dereferences the object pointer, and a null
// control block makes the caller-side shared_ptr destructor a no-op.

struct Nt16 { char d[16]; ~Nt16() {} };
extern "C" {
void* memcpy(void*, const void*, unsigned long);
void* memset(void*, int, unsigned long);
}

// {reflectorObj, ctrl} pair installed by the service before factories run.
static char gInnerStore[16];

extern "C" void A52sxqC2SetInnerStore(const void* sharedPtr16) {
    memcpy(gInnerStore, sharedPtr16, 16);
}

// Fake object: vptr only; slot +0x38 returns the param reflector shared_ptr
// {obj,ctrl} installed by the host (copied verbatim from the platform store's
// mParamReflector); every other slot is a no-op.
static void noop() {}
static Nt16 innerStoreRet(void* self) {
    Nt16 r;
    memcpy(r.d, gInnerStore, 16);
    void* ctrl = *(void**)(gInnerStore + 8);
    if (ctrl) __atomic_add_fetch((long*)ctrl + 1, 1, __ATOMIC_SEQ_CST);
    return r;
}

struct FakeSecStore {
    void* vptr;
    char pad[56];
};

static void* gVtbl[8] = {
    (void*)noop, (void*)noop, (void*)noop, (void*)noop,
    (void*)noop, (void*)noop, (void*)noop, (void*)&innerStoreRet,
};
static FakeSecStore gFake = { (void*)gVtbl };

// Mangled name is produced naturally: namespace android, no parameters.
namespace android {
Nt16 GetCodec2SecComponentStore() {
    Nt16 r;
    void* p = &gFake;
    memcpy(r.d, &p, 8);       // object pointer
    memset(r.d + 8, 0, 8);    // null control block: caller dtor becomes a no-op
    return r;
}
}
