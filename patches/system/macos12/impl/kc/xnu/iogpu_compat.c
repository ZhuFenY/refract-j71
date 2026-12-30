/*
 * IOAcceleratorFamily2 协议翻译：macOS 12 的 IOAccelerator.framework 按 macOS 编号打开加速器、发选择子，
 * 宿主是 iPadOS 15 内核的 AGXG4G（A8X）。这里在 AGX 最派生类的入口把 macOS 编号换成 iOS 编号：
 *
 *   newUserClient 类型（IOGraphicsAccelerator2::newUserClient 4 参版，AGXAcceleratorG4G_A0 实际走它）：
 *     macOS 5 device / 6 shared / 8 command queue -> iOS 1 / 2 / 4；其余一律 kIOReturnUnsupported
 *     （iOS 0 是 GL context，macOS 0 是 surface、1 是 GL context，编号撞车，不放行）。
 *   选择子：>= 0x1000 表示调用方已是 iOS 编号（AGXMetalA8X 的私有调用由另一路 +0x1000），减掉原样放行；
 *     否则按 macOS -> iOS 表映射，iOS 没有的返回 kIOReturnUnsupported。
 *     device：AGXDevice 没覆盖 externalMethod（走 IOUserClient 旧式 IOExternalMethod 表），挂
 *             AGXDevice::getTargetAndMethodForIndex，返回 NULL 即 kIOReturnUnsupported。
 *             2 get_event_machine：IOAccelerator.framework（Metal 路径）传 0x258，与 iOS 同；传 0x218 的是
 *             IOGPU.framework（另一套编号，未支持），尺寸不符被 shim 拒掉，无害。
 *     shared：AGXSharedUserClient::externalMethod；macOS 0xa setup_dirty_ring / 0xb process_dirty_commands
 *             iOS 没有，在这里实现。
 *     command queue：AGXCommandQueue::externalMethod；两边编号一致（0..5）。
 *
 * 挂钩跳板（hooks.S 的 IOGPU 宏）把入口参数 x0..x5 原样传进来；返回值 bit32=1 表示不进原函数、
 * 直接以低 32 位返回，否则低 32 位是换过的类型/选择子，跳板写回对应寄存器后进原函数。
 *
 * 脏区环（macOS IOAccelerator 反汇编确认的语义）：0xa 结构输出 {u64 hdr, u64 prod, u64 ring}，
 * hdr -> {u32 consumer, u32 size(项数，2 的幂)}，prod -> u32 producer，ring 是 size 个 16 字节项；
 * 用户态写项后推进 producer，空间不够或首次就调 0xb。A8X 是统一内存，没有 managed 存储要回写，
 * 0xb 只把 consumer 追到 producer（丢弃项）。环在调用者 task 里分配用户内存，按 (client, task) 记在 kalloc 的小表里（满了淘汰最久没用的）。
 */
typedef unsigned char uint8_t;
typedef unsigned int uint32_t;
typedef unsigned long long uint64_t;
typedef unsigned long size_t;
typedef uint64_t user_addr_t;
typedef int kern_return_t;
typedef int IOReturn;
typedef struct lck_mtx lck_mtx_t;
typedef struct task *task_t;
typedef struct vm_map *vm_map_t;

#define kIOReturnSuccess      0
#define kIOReturnNoMemory     ((IOReturn)0xE00002BD)
#define kIOReturnBadArgument  ((IOReturn)0xE00002C2)
#define kIOReturnUnsupported  ((IOReturn)0xE00002C7)
#define kIOReturnNotReady     ((IOReturn)0xE00002D8)

#define Z_WAITOK 0x0000
#define Z_ZERO   0x0004
#define Z_NOFAIL 0x8000
#define VM_FLAGS_ANYWHERE 0x0001

extern int copyin(user_addr_t, void *, size_t);
extern int copyout(const void *, user_addr_t, size_t);
extern void *kalloc_data(size_t, int);
extern void *lck_grp_alloc_init(const char *, void *);
extern lck_mtx_t *lck_mtx_alloc_init(void *, void *);
extern void lck_mtx_lock(lck_mtx_t *);
extern void lck_mtx_unlock(lck_mtx_t *);
extern task_t current_task(void);
extern vm_map_t get_task_map(task_t);
extern kern_return_t mach_vm_allocate_external(vm_map_t, uint64_t *, uint64_t, int);

/* xnu-8020 IOExternalMethodArguments；偏移已对照宿主 IOUserClient::externalMethod 的访问
 * （scalarInputCount +0x28、structureInputSize +0x38、structureInputDescriptor +0x40、scalarOutputCount +0x50、
 *  structureOutputSize +0x60、structureOutputDescriptor +0x68） */
struct IOExternalMethodArguments {
	uint32_t version;                       /* 0x00 */
	uint32_t selector;                      /* 0x04 */
	uint32_t asyncWakePort;                 /* 0x08 */
	uint32_t pad0;
	uint64_t *asyncReference;               /* 0x10 */
	uint32_t asyncReferenceCount;           /* 0x18 */
	uint32_t pad1;
	const uint64_t *scalarInput;            /* 0x20 */
	uint32_t scalarInputCount;              /* 0x28 */
	uint32_t pad2;
	const void *structureInput;             /* 0x30 */
	uint32_t structureInputSize;            /* 0x38 */
	uint32_t pad3;
	void *structureInputDescriptor;         /* 0x40 */
	uint64_t *scalarOutput;                 /* 0x48 */
	uint32_t scalarOutputCount;             /* 0x50 */
	uint32_t pad4;
	void *structureOutput;                  /* 0x58 */
	uint32_t structureOutputSize;           /* 0x60 */
	uint32_t pad5;
	void *structureOutputDescriptor;        /* 0x68 */
	uint32_t structureOutputDescriptorSize; /* 0x70 */
};

_Static_assert(__builtin_offsetof(struct IOExternalMethodArguments, scalarInputCount) == 0x28, "args");
_Static_assert(__builtin_offsetof(struct IOExternalMethodArguments, structureOutput) == 0x58, "args");
_Static_assert(__builtin_offsetof(struct IOExternalMethodArguments, structureOutputSize) == 0x60, "args");

/* 跳板返回约定 */
#define PASS(v)  ((uint64_t)(uint32_t)(v))
#define RET(v)   ((1ULL << 32) | (uint64_t)(uint32_t)(v))

#define IOS_SEL      0x1000u                    /* 已是 iOS 编号 */
#define NONE         0xff
#define SEL_DIRTY_SETUP   0xa                   /* macOS shared：setup_dirty_ring */
#define SEL_DIRTY_PROCESS 0xb                   /* macOS shared：process_dirty_commands */
#define QUEUE_METHODS     6                     /* iOS IOAccelCommandQueue2 Dispatch[6]，macOS 同号 */

#ifndef IOGPU_FAMILY_V2
/* macOS IOAccelDevice2::sDeviceMethods -> iOS IOExternalMethod[8]（3 get_surface_info、4 set_stereo 没有） */
static const uint8_t device_map[] = { 0, 1, 2, NONE, NONE, 3, 4, 5, 6, 7 };
#endif
#ifdef IOGPU_FAMILY_V2
/* J71（iPadOS 17.7）：AGXDeviceUserClient 父类 IOGPUDeviceUserClient，挂 AGX externalMethod 入口
 * 0xfffffff00600cf54（0x107/0x108 特判之前）翻译 w1。AGX 16 项私有方法三代序号对齐、仅基址不同：
 * macOS 12.6 0x29..0x33（kAGXDeviceMethods[11]）、J171 0x25..0x2f、J71 0x100..0x10f。
 * 逐项：0 getDeviceConfig/1 getDeviceInfo/2 getDriverInfo/3,4,6 废弃 stub/
 * 5 performanceCounterSamplerControl/7 s_set_qos_notification_port/8 s_set_command_queue_config/
 * 9 consistentPerfStateControl/10 getDeviceUserVARange/11,12,15 J71 新增 stub/
 * 13 performanceStateAssertion/14 空槽。
 * 下表 macOS IOGPUDeviceUserClient selector -> J71 selector（J171 map 最后两项修正：
 * iOS 17.7 在 ios0x23 插入新方法，mac 0x27/0x28 跳到 ios0x24/0x25）。
 * 后续必做（本轮仅翻译 selector，未做 args 翻译）：5 处签名演进
 * （create_notificationqueue scalIn 0->2、create_mtlevent scalOut2->scalIn1+structOut0x18、
 * set_resources_purgeable 在 J71 为 stub Unsupported、submit_command_buffers scalIn1->4、
 * set_cq_priority scalOut0->1）；AGX idx0/1 structOut 变大（0x68->0x80、0x70->0x88）；
 * restricted 标志 client+0x103 在 mac 用户态 client 上的实际取值确认。 */
static const uint8_t iogpu_v3_device_map[0x29] = {
	0x00, 0x01, 0x02, NONE,          /* 3 get_surface_info iOS 无 */
	0x03, 0x04, 0x05, 0x06, 0x07, 0x08, 0x09, 0x0a, 0x0b, 0x0c,
	NONE,                            /* 0x0e mac 空项 */
	0x0d, 0x0e, 0x0f, 0x10, 0x11,
	NONE, NONE,                      /* 0x14/0x15 mac 空项 */
	0x12, 0x13, 0x14, 0x15, 0x16, 0x17, 0x18, 0x19, 0x1a, 0x1b,
	0x1c, 0x1d, 0x1e, 0x1f, 0x20, 0x21, 0x22,
	0x24, 0x25,                      /* 跳过 J71 新插入的 ios0x23 */
};
#endif
/* macOS IOAccelSharedUserClient2::sSharedMethods -> iOS IOExternalMethod[15]
 * （5 get_surface_info、6 get_resource_info、0x10 disconnect_peer、0x12 get_resource_offset 没有；0xa/0xb 本文件实现） */
static const uint8_t shared_map[] = { 0, 1, 2, 3, 4, NONE, NONE, 5, 6, 7, NONE, NONE, 8, 9, 0xa, 0xb, NONE, 0xc, NONE, 0xd, 0xe };

/* ---- 脏区环 ---- */
#define RING_ENTRIES 256u                       /* 2 的幂 */
#define RING_ENTRY   16u
#define RING_PROD    0x40u                      /* 映射内偏移：hdr 0、producer 0x40、环 0x80 */
#define RING_BASE    0x80u
#define RING_ALLOC   0x2000u
#define RING_SLOTS   128u

struct ring_slot {
	void *client;
	task_t task;
	uint64_t base;                          /* 用户地址；0 = 空位 */
	uint64_t stamp;                         /* 最近使用时刻：满了淘汰最久没用的（死进程的环不再被访问） */
};

struct iogpu_state {
	lck_mtx_t *mtx;
	uint64_t clock;
	struct ring_slot slot[RING_SLOTS];
};

static struct iogpu_state *S;                  /* 唯一可写全局，启动钩子 kalloc */

void refract_iogpu_startup(void)
{
	struct iogpu_state *s;
	if (S != 0) {
		return;
	}
	s = kalloc_data(sizeof(*s), Z_WAITOK | Z_ZERO | Z_NOFAIL);
	s->mtx = lck_mtx_alloc_init(lck_grp_alloc_init("refract_iogpu", 0), 0);
	__atomic_store_n(&S, s, __ATOMIC_RELEASE);
}

/* 调用方持锁；找到就刷新使用时刻。victim 非空时顺便给出可覆盖的位（同键优先，其次空位/最久没用） */
static struct ring_slot *ring_find(struct iogpu_state *s, void *client, task_t task, struct ring_slot **victim)
{
	struct ring_slot *e, *old = &s->slot[0];
	uint32_t i;
	for (i = 0; i < RING_SLOTS; i++) {
		e = &s->slot[i];
		if (e->base != 0 && e->client == client && e->task == task) {
			e->stamp = ++s->clock;
			if (victim != 0) {
				*victim = e;
			}
			return e;
		}
		if (e->stamp < old->stamp) {
			old = e;                    /* 空位 stamp 为 0，自然最先选中 */
		}
	}
	if (victim != 0) {
		*victim = old;
	}
	return 0;
}

/* macOS 0xa：无输入，结构输出 0x18 字节 {hdr, prod, ring} */
static IOReturn dirty_setup(void *client, struct IOExternalMethodArguments *args)
{
	struct iogpu_state *s = __atomic_load_n(&S, __ATOMIC_ACQUIRE);
	task_t task = current_task();
	struct ring_slot *e;
	uint64_t base = 0, *out;
	uint32_t hdr[2];
	IOReturn ret = kIOReturnSuccess;

	if (s == 0) {
		return kIOReturnNotReady;
	}
	if (args->structureOutput == 0 || args->structureOutputSize < 3 * sizeof(uint64_t)) {
		return kIOReturnBadArgument;
	}
	/* 每次都新分配：同一 (client, task) 指针对可能是释放后复用的新实例，旧地址不可信；
	 * 正常一个 shared 连接只建一次环，重复调用只漏掉旧环（随 task 退出回收） */
	lck_mtx_lock(s->mtx);
	(void)ring_find(s, client, task, &e);
	if (mach_vm_allocate_external(get_task_map(task), &base, RING_ALLOC, VM_FLAGS_ANYWHERE) != 0) {
		ret = kIOReturnNoMemory;
	} else {
		/* 新分配的页全零：consumer = producer = 0，只需写项数 */
		hdr[0] = 0;
		hdr[1] = RING_ENTRIES;
		if (copyout(hdr, base, sizeof(hdr)) != 0) {
			ret = kIOReturnNoMemory;
		} else {
			e->client = client;
			e->task = task;
			e->base = base;
			e->stamp = ++s->clock;
		}
	}
	lck_mtx_unlock(s->mtx);
	if (ret != kIOReturnSuccess) {
		return ret;
	}
	out = args->structureOutput;
	out[0] = base;
	out[1] = base + RING_PROD;
	out[2] = base + RING_BASE;
	args->structureOutputSize = 3 * sizeof(uint64_t);
	return kIOReturnSuccess;
}

/* macOS 0xb：无参数；统一内存无回写，consumer 追到 producer */
static IOReturn dirty_process(void *client)
{
	struct iogpu_state *s = __atomic_load_n(&S, __ATOMIC_ACQUIRE);
	struct ring_slot *e;
	uint64_t base = 0;
	uint32_t prod;

	if (s == 0) {
		return kIOReturnNotReady;
	}
	lck_mtx_lock(s->mtx);
	e = ring_find(s, client, current_task(), 0);
	if (e != 0) {
		base = e->base;
	}
	lck_mtx_unlock(s->mtx);
	if (base == 0) {
		return kIOReturnSuccess;                /* 没建过环：没有可处理的项 */
	}
	if (copyin(base + RING_PROD, &prod, sizeof(prod)) != 0 || copyout(&prod, base, sizeof(prod)) != 0) {
		return kIOReturnBadArgument;
	}
	return kIOReturnSuccess;
}

/* ---- 挂钩入口 ---- */

/* IOGraphicsAccelerator2::newUserClient(this, task, securityID, type, IOUserClient **handler) */
uint64_t refract_iogpu_newuc(void *accel, void *task, void *security, uint32_t type, void **handler)
{
	(void)accel;
	(void)task;
	(void)security;
#ifdef IOGPU_NEWUC_V2
	{
		uint32_t lo = type & 0xffffu, hi = type & 0xffff0000u;
		if (lo == 5u) {
			return PASS(hi | 1u);
		}
		if (lo == 1u || lo == 0x21u) {
			return PASS(type);
		}
	}
#else
	if (type == 5) {
		return PASS(1);
	}
	if (type == 6) {
		return PASS(2);
	}
	if (type == 8) {
		return PASS(4);
	}
#endif
	if (handler != 0) {
		*handler = 0;
	}
	return RET(kIOReturnUnsupported);
}

#ifdef IOGPU_FAMILY_V2
/* AGXDeviceUserClient::externalMethod(this, selector, args, dispatch, target, reference)：
 * 入口挂钩、0x107/0x108 dispatch 特判之前翻译 selector（w1），args->selector 同步。 */
uint64_t refract_iogpu_dev(void *client, uint32_t selector, struct IOExternalMethodArguments *args)
{
	uint32_t sel;
	(void)client;
	if (selector >= IOS_SEL) {
		sel = selector - IOS_SEL;       /* 调用方已是 iOS 编号 */
	} else if (selector >= 0x100u && selector <= 0x10fu) {
		sel = selector;                 /* 17.7 AGXMetal 已是 J71 编号，直通 */
	} else if (selector >= 0x25u && selector <= 0x2fu && args != 0 &&
	           args->scalarInputCount == 0 && args->structureOutputSize != 0) {
		sel = 0x100u + (selector - 0x25u);  /* iPadOS 15.7 AGXMetal 的 AGX 私有段搬基址（args 判别防误伤 IOGPU 标量方法） */
	} else if (selector < sizeof(iogpu_v3_device_map)) {
		if (iogpu_v3_device_map[selector] == NONE) {
			return RET(kIOReturnUnsupported);
		}
		sel = iogpu_v3_device_map[selector];
	} else if (selector >= 0x29u && selector <= 0x31u) {
		sel = selector;                 /* 不确定项：先按 J71 IOGPU 新方法直通，待实机日志验证（见 progress） */
	} else if (selector == 0x32u) {
		sel = 0x109u;                   /* mac AGX idx9 consistentPerfStateControl */
	} else if (selector == 0x33u) {
		sel = 0x10au;                   /* mac AGX idx10 getDeviceUserVARange */
	} else {
		return RET(kIOReturnUnsupported);
	}
	if (args != 0) {
		args->selector = sel;
	}
	return PASS(sel);
}
#else
/* AGXDevice::getTargetAndMethodForIndex(this, IOService **target, UInt32 index)：返回 NULL = 不支持 */
uint64_t refract_iogpu_dev(void *client, void **target, uint32_t index)
{
	(void)client;
	(void)target;
	if (index >= IOS_SEL) {
		return PASS(index - IOS_SEL);
	}
	if (index < sizeof(device_map) && device_map[index] != NONE) {
		return PASS(device_map[index]);
	}
	return RET(0);
}
#endif

/* AGXSharedUserClient::externalMethod(this, selector, args, dispatch, target, reference) */
uint64_t refract_iogpu_shared(void *client, uint32_t selector, struct IOExternalMethodArguments *args)
{
	uint32_t sel;
	if (selector >= IOS_SEL) {
		sel = selector - IOS_SEL;
	} else if (selector == SEL_DIRTY_SETUP) {
		return RET(dirty_setup(client, args));
	} else if (selector == SEL_DIRTY_PROCESS) {
		return RET(dirty_process(client));
	} else if (selector < sizeof(shared_map) && shared_map[selector] != NONE) {
		sel = shared_map[selector];
	} else {
		return RET(kIOReturnUnsupported);
	}
	args->selector = sel;
	return PASS(sel);
}

/* AGXCommandQueue::externalMethod(this, selector, args, dispatch, target, reference) */
uint64_t refract_iogpu_queue(void *client, uint32_t selector, struct IOExternalMethodArguments *args)
{
	uint32_t sel;
	(void)client;
	if (selector >= IOS_SEL) {
		sel = selector - IOS_SEL;
	} else if (selector < QUEUE_METHODS) {
		sel = selector;
	} else {
		return RET(kIOReturnUnsupported);
	}
	args->selector = sel;
	return PASS(sel);
}

#ifdef CLCD_SWAP_V2
/*
 * IOMFB swap 记录 macOS 0x320 -> iOS 17.7 0x508 转换（J71 clcd_swap）。
 * 两边 swap_submit 反汇编逐字段对照（mac 0x9b535b4 / J71 0x5cd1224，均为未优化代码）：
 *   [0x00,0x40)   同偏移（0x00/0x10/0x18/0x20/0x28/0x30/0x38 均为 x64 字段）
 *   [0x50,0x260)  -> [0x98,0x2a8)  (+0x48)：swapId 0x50->0x98、surfaceId[4] 0x54->0x9c、
 *                 qword[4] 0x64->0xac、u32[4] 0xa4->0xec、float[4] 0xb4->0xfc、qword[4] 0xc4->0x10c、
 *                 0x104..0x140 标量组 -> 0x14c..0x188、count[4] 0x140->0x188、
 *                 矩阵[4][4]qword 0x150->0x198、qword 0x250->0x298
 *   [0x260,0x2e6) -> [0x2cc,0x352) (+0x6c)：字节 0x260->0x2cc、21 字节项数组[5] 0x261->0x2cd、
 *                 字节组 0x2ca..0x2e5 -> 0x336..0x351
 * 插入区 [0x40,0x98) 的后段、[0x2a8,0x2cc) 与尾部 [0x352,0x508) 在 swap_submit 中不读
 * （尾部仅 0x503 起 4 字节标志数组被读，&1），按内核自身默认模板填充：
 * 全 0xaa，-1 区为模板实测的 0x35c+40 / 0x3db+8 / 0x3fb+4 / 0x403+4
 * （J71 模板 0x5456d0c，DisplayPipe 构造默认记录时整表拷贝；mac 模板同为 0xaa/-1 哨兵）。
 * mac 独有的 +0x2ea 插入字节与末尾 double 不带入。
 * 转换后直调 provider（this+0xd8）vtable[0x590] swap_submit(provider, 记录, this, 0)，
 * 与原包装函数成功路径一致，返回值 bit32 置位跳过原函数；非 0x320 原样放行。
 */
uint64_t refract_clcd_swap(void *client, const uint8_t *rec, uint32_t size)
{
	if (size != 0x320 || rec == 0) {
		return PASS(size);
	}
	{
		uint8_t buf[0x508];
		void *provider;
		uint32_t (*swap_submit)(void *, void *, void *, void *);
		uint32_t i;
		for (i = 0; i < sizeof(buf); i++) {
			buf[i] = 0xaa;
		}
		for (i = 0; i < 40; i++) {
			buf[0x35c + i] = 0xff;
		}
		for (i = 0; i < 8; i++) {
			buf[0x3db + i] = 0xff;
		}
		for (i = 0; i < 4; i++) {
			buf[0x3fb + i] = 0xff;
			buf[0x403 + i] = 0xff;
		}
		for (i = 0; i < 0x50; i++) {
			buf[i] = rec[i];
		}
		for (i = 0; i < 0x260 - 0x50; i++) {
			buf[0x98 + i] = rec[0x50 + i];
		}
		for (i = 0; i < 0x2e6 - 0x260; i++) {
			buf[0x2cc + i] = rec[0x260 + i];
		}
		provider = *(void **)((uint8_t *)client + 0xd8);
		swap_submit = *(uint32_t (**)(void *, void *, void *, void *))
		    (*(uint8_t **)provider + 0x590);
		return RET(swap_submit(provider, buf, client, 0));
	}
}
#endif
