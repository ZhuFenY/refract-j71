/* Derived from the local J171 T8010 source export. Standalone graphics ABI
 * candidate; not registered in the J71 rootfs or boot graph. */
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <stdio.h>
#include <dlfcn.h>
#include <pthread.h>
#include <stdbool.h>
#include <stdarg.h>
extern void *oglCodeGenServiceGenerateIR(void *ctx, const void *data, size_t len);
struct twine { const void *lhs, *rhs; uint8_t lk, rk, pad[6]; };
static struct {
    void *(*named)(void *, const char *);
    void (*setname)(void *, const char *);
    void *(*modctx)(void *);
    unsigned (*nmd_cnt)(void *, const char *);
    void (*nmd_ops)(void *, const char *, void **);
    unsigned (*md_cnt)(void *);
    void (*md_ops)(void *, void **);
    const char *(*md_str)(void *, unsigned *);
    void *(*mk_mdstr)(void *, const char *, unsigned);
    void *(*mk_mdnode)(void *, void **, unsigned);
    void *(*val2md)(void *);
    void *(*is_constant_int)(void *);
    uint64_t (*zext)(void *);
    void *(*get_nmd)(void *, const struct twine *);
    void (*set_nmd_op)(void *, unsigned, void *);
} L;
static pthread_once_t llvm_once = PTHREAD_ONCE_INIT;

static void resolve_llvm(void) {
    L.named = dlsym(RTLD_DEFAULT, "LLVMGetNamedFunction");
    L.setname = dlsym(RTLD_DEFAULT, "LLVMSetValueName");
    L.modctx = dlsym(RTLD_DEFAULT, "LLVMGetModuleContext");
    L.nmd_cnt = dlsym(RTLD_DEFAULT, "LLVMGetNamedMetadataNumOperands");
    L.nmd_ops = dlsym(RTLD_DEFAULT, "LLVMGetNamedMetadataOperands");
    L.md_cnt = dlsym(RTLD_DEFAULT, "LLVMGetMDNodeNumOperands");
    L.md_ops = dlsym(RTLD_DEFAULT, "LLVMGetMDNodeOperands");
    L.md_str = dlsym(RTLD_DEFAULT, "LLVMGetMDString");
    L.mk_mdstr = dlsym(RTLD_DEFAULT, "LLVMMDStringInContext");
    L.mk_mdnode = dlsym(RTLD_DEFAULT, "LLVMMDNodeInContext");
    L.val2md = dlsym(RTLD_DEFAULT, "LLVMValueAsMetadata");
    L.is_constant_int = dlsym(RTLD_DEFAULT, "LLVMIsAConstantInt");
    L.zext = dlsym(RTLD_DEFAULT, "LLVMConstIntGetZExtValue");
    L.get_nmd = dlsym(RTLD_DEFAULT, "_ZNK4llvm6Module16getNamedMetadataERKNS_5TwineE");
    L.set_nmd_op = dlsym(RTLD_DEFAULT, "_ZN4llvm11NamedMDNode10setOperandEjPNS_6MDNodeE");
}
static void fixup_entry_name(void *mod) {
    if (!mod || !L.named || !L.setname) return;
    if (!L.named(mod, "__main")) {
        void *m = L.named(mod, "#main");
        if (!m) m = L.named(mod, "main");
        if (m) L.setname(m, "__main");
    }
}
struct stage_map {
    int has_ub; unsigned ub_slot;
    int tex_n, samp_n;
    unsigned tex_slot[32], samp_slot[32];
};
static void patch_stage(void *mod, const char *nmd_name, struct stage_map *sm) {
    memset(sm, 0, sizeof(*sm));
    if (!L.nmd_cnt || !L.nmd_ops || !L.md_cnt || !L.md_ops || !L.md_str) return;
    unsigned count = L.nmd_cnt(mod, nmd_name);
    void *entries[4] = {0};
    if (!count || count > sizeof(entries) / sizeof(*entries)) return;
    void *ctx = L.modctx ? L.modctx(mod) : NULL;
    L.nmd_ops(mod, nmd_name, entries);
    void *entry = entries[0]; if (!entry) return;
    unsigned eops_n = L.md_cnt(entry); if (eops_n < 3 || eops_n > 16) return;
    void *eops[16] = {0}; L.md_ops(entry, eops);
    void *ins = eops[2]; if (!ins) return;
    unsigned nins = L.md_cnt(ins); if (!nins || nins > 64) return;
    void *args[64] = {0}; L.md_ops(ins, args);
    int changed = 0;
    for (unsigned i = 0; i < nins; i++) {
        void *a = args[i]; if (!a) continue;
        unsigned k = L.md_cnt(a); if (k < 2 || k > 30) continue;
        void *ops[32] = {0}; L.md_ops(a, ops);
        if (!ops[1]) continue;
        unsigned kl = 0; const char *kind = L.md_str(ops[1], &kl); if (!kind) continue;
        int is_b = (kl == 10 && !memcmp(kind, "air.buffer", 10));
        int is_t = (kl == 11 && !memcmp(kind, "air.texture", 11));
        int is_s = (kl == 11 && !memcmp(kind, "air.sampler", 11));
        if (!is_b && !is_t && !is_s) continue;
        unsigned loc = 0; int hl = 0, hn = 0; char cur[32] = {0};
        for (unsigned j = 0; j + 1 < k; j++) {
            if (!ops[j] || !ops[j+1]) continue;
            unsigned sl = 0; const char *s = L.md_str(ops[j], &sl); if (!s) continue;
            if (sl == 18 && !memcmp(s, "air.location_index", 18) &&
                L.is_constant_int && L.zext && L.is_constant_int(ops[j+1])) {
                uint64_t slot = L.zext(ops[j+1]);
                if (slot <= UINT32_MAX) { loc = (unsigned)slot; hl = 1; }
            }
            else if (sl == 12 && !memcmp(s, "air.arg_name", 12)) {
                unsigned nl = 0; const char *ns = L.md_str(ops[j+1], &nl);
                if (ns && nl > 0) { if (nl > 31) nl = 31; memcpy(cur, ns, nl); cur[nl] = 0; hn = 1; }
            }
        }
        if (!hl) continue;
        char nm[32];
        if (hn) snprintf(nm, sizeof(nm), "%s", cur);
        else {
            if (is_b && !sm->has_ub) snprintf(nm, sizeof(nm), "%suniform_buffer", (nmd_name[4] == 'v') ? "vs_" : "fs_");
            else snprintf(nm, sizeof(nm), is_b ? "_b%u" : (is_t ? "_t%u" : "_s%u"), loc);
            if (ctx && L.mk_mdstr && L.mk_mdnode && k + 2 <= 32) {
                ops[k] = L.mk_mdstr(ctx, "air.arg_name", 12);
                ops[k+1] = L.mk_mdstr(ctx, nm, (unsigned)strlen(nm));
                void *nn = ops[k] && ops[k+1] ? L.mk_mdnode(ctx, ops, k + 2) : NULL;
                if (nn) { args[i] = nn; changed = 1; }
            }
        }
        if (is_b && !sm->has_ub) { sm->has_ub = 1; sm->ub_slot = loc; }
        else if (is_t && sm->tex_n < 32) sm->tex_slot[sm->tex_n++] = loc;
        else if (is_s && sm->samp_n < 32) sm->samp_slot[sm->samp_n++] = loc;
    }
    if (changed && ctx && L.mk_mdnode && L.get_nmd && L.set_nmd_op && L.val2md) {
        void *new_ins = L.mk_mdnode(ctx, args, nins);
        if (new_ins) {
            eops[2] = new_ins;
            void *new_entry = L.mk_mdnode(ctx, eops, eops_n);
            struct twine tw = { nmd_name, NULL, 3, 1, {0} };
            void *nmd = L.get_nmd(mod, &tw);
            if (new_entry && nmd) {
                void *md = L.val2md(new_entry);
                if (md) L.set_nmd_op(nmd, 0, md);
            }
        }
    }
}
/* snprintf reports the would-have-written length. Never return a partial
 * plist or advance a cursor by a truncated write. */
static bool append_xml(char *buf, size_t cap, size_t *used, const char *fmt, ...)
    __attribute__((format(printf, 4, 5)));

static bool append_xml(char *buf, size_t cap, size_t *used, const char *fmt, ...)
{
    if (*used >= cap) return false;
    va_list args;
    va_start(args, fmt);
    int n = vsnprintf(buf + *used, cap - *used, fmt, args);
    va_end(args);
    if (n < 0 || (size_t)n >= cap - *used) return false;
    *used += (size_t)n;
    return true;
}

static bool emit_dict(char *buf, size_t cap, size_t *used,
                       const char *prefix, const char *key, const unsigned slots[], int n)
{
    if (n < 0 || n > 32) return false;
    if (n == 0) return true;
    if (!append_xml(buf, cap, used, "<key>%s%s</key><dict>", prefix, key)) return false;
    for (int i = 0; i < n; i++) {
        bool repeated = false;
        for (int j = 0; j < i; j++) {
            if (slots[j] == slots[i]) { repeated = true; break; }
        }
        if (!repeated &&
            !append_xml(buf, cap, used, "<key>%u</key><integer>%u</integer>", slots[i], slots[i]))
            return false;
    }
    return append_xml(buf, cap, used, "</dict>");
}

static bool emit_stage(char *buf, size_t cap, size_t *used, const char *prefix,
                        const struct stage_map *sm)
{
    return (!sm->has_ub ||
            append_xml(buf, cap, used, "<key>%suniform_buffer</key><integer>%u</integer>",
                       prefix, sm->ub_slot)) &&
           emit_dict(buf, cap, used, prefix, "TextureBinding", sm->tex_slot, sm->tex_n) &&
           emit_dict(buf, cap, used, prefix, "SamplerBinding", sm->samp_slot, sm->samp_n);
}

static bool serialize_maps(char *buf, size_t cap, size_t *len,
                           const struct stage_map *vs, const struct stage_map *fs)
{
    size_t used = 0;
    *len = 0;
    if (!append_xml(buf, cap, &used,
        "<?xml version=\"1.0\" encoding=\"UTF-8\"?>"
        "<!DOCTYPE plist PUBLIC \"-//Apple//DTD PLIST 1.0//EN\" \"http://www.apple.com/DTDs/PropertyList-1.0.dtd\">"
        "<plist version=\"1.0\"><dict><key>LinkerScript_module</key><true/>") ||
        !emit_stage(buf, cap, &used, "vs_", vs) ||
        !emit_stage(buf, cap, &used, "fs_", fs) ||
        !append_xml(buf, cap, &used, "</dict></plist>"))
        return false;
    *len = used;
    return true;
}

static void build_ret(void *mod, void **rd, size_t *rl)
{
    struct stage_map vs, fs;
    if (rd) *rd = NULL;
    if (rl) *rl = 0;
    patch_stage(mod, "air.vertex", &vs);
    patch_stage(mod, "air.fragment", &fs);
    if (!rd || !rl) return;
    if (!vs.has_ub && !fs.has_ub && !vs.tex_n && !fs.tex_n && !vs.samp_n && !fs.samp_n)
        return;
    const size_t cap = 8192;
    char *buf = malloc(cap);
    if (!buf) return;
    if (!serialize_maps(buf, cap, rl, &vs, &fs)) { free(buf); return; }
    *rd = buf;
}

void *oglCodeGenServiceGenerateIRWithPluginData(
    void *ctx, const void *data, size_t len, const void *pd, size_t pl) {
    (void)pd; (void)pl;
    (void)pthread_once(&llvm_once, resolve_llvm);
    void *r = oglCodeGenServiceGenerateIR(ctx, data, len);
    fixup_entry_name(r);
    if (r) { struct stage_map s; patch_stage(r, "air.vertex", &s); patch_stage(r, "air.fragment", &s); }
    return r;
}
void *oglCodeGenServiceGenerateIRWithPluginDataAndPluginReturnData(
    void *ctx, const void *data, size_t len, const void *pd, size_t pl,
    void **rd, size_t *rl) {
    (void)pd; (void)pl;
    (void)pthread_once(&llvm_once, resolve_llvm);
    void *r = oglCodeGenServiceGenerateIR(ctx, data, len);
    fixup_entry_name(r);
    if (r) build_ret(r, rd, rl);
    else { if (rd) *rd = NULL; if (rl) *rl = 0; }
    return r;
}
