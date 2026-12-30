/* Standalone test; uses dummy inputs, not an Apple shader or a loaded driver. */
#include <assert.h>
#include "../patches/device/t8010/macos12/impl/rootfs/glvm_bridge.c"

void *oglCodeGenServiceGenerateIR(void *ctx, const void *data, size_t len)
{
    (void)data;
    (void)len;
    return ctx;
}

static unsigned too_many_entries(void *mod, const char *name)
{
    (void)mod;
    (void)name;
    return 5;
}

static void unexpected_copy(void *mod, const char *name, void **out)
{
    (void)mod;
    (void)name;
    (void)out;
    assert(0 && "LLVM getter called with an undersized array");
}

static unsigned no_operands(void *node)
{
    (void)node;
    return 0;
}

static void zero_get(void *node, void **out)
{
    (void)node;
    (void)out;
}

static const char *no_string(void *node, unsigned *len)
{
    (void)node;
    *len = 0;
    return NULL;
}

int main(void)
{
    L.nmd_cnt = too_many_entries;
    L.nmd_ops = unexpected_copy;
    L.md_cnt = no_operands;
    L.md_ops = zero_get;
    L.md_str = no_string;
    int fixture = 0;
    struct stage_map ignored;
    patch_stage(&fixture, "air.vertex", &ignored);
    assert(!ignored.has_ub && !ignored.tex_n && !ignored.samp_n);

    struct stage_map maps = { .has_ub = 1, .ub_slot = 3, .tex_n = 32, .samp_n = 32 };
    for (unsigned i = 0; i < 32; i++) {
        maps.tex_slot[i] = UINT32_MAX - i;
        maps.samp_slot[i] = i;
    }
    char short_buffer[32], output[8192];
    size_t len = 37;
    assert(!serialize_maps(short_buffer, sizeof(short_buffer), &len, &maps, &maps));
    assert(len == 0);
    assert(serialize_maps(output, sizeof(output), &len, &maps, &maps));
    assert(len == strlen(output));
    assert(!serialize_maps(output, len, &len, &maps, &maps) && len == 0);
    assert(serialize_maps(output, sizeof(output), &len, &maps, &maps));
    assert(fwrite(output, 1, len, stdout) == len);
}
