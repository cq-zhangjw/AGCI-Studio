# 46 - 系统状态监控：GPU 矫正 + CPU / 内存展示

> 状态：已实施 · 日期：2026-12-13

## 1. 问题

原 `/api/models` 把 GPU 指标硬编码为 `available=False`，前端左侧面板与顶部栏一律显示"CUDA 不可用 / GPU 不可用"。
原因：推理走外部 CLI 子进程、进程内不驻留 CUDA 上下文，旧逻辑因此不采集任何真实 GPU 信息，但误把"不可用"展示给用户。

## 2. 后端改动

### 2.1 新增 `utils/system_info.py`

轻量系统状态探测，全部兜底、不抛异常：

- **GPU**：调用 `nvidia-smi --query-gpu=name,memory.total,memory.used,utilization.gpu`（子进程，2s 超时），解析显存总量/已用（MB）、显存占用百分比、GPU 计算利用率；无驱动或失败 → `available=False`。
- **CPU**：`psutil.cpu_percent()` 占用百分比 + 逻辑核数。
- **内存**：`psutil.virtual_memory()` 总量/已用（MB）+ 占用百分比。
- 说明：后端仍下发 GPU 利用率与 CPU 核数字段；前端面板只展示显存占用与 CPU 占用，利用率/核数不在面板显示。
- `psutil` 缺失时 CPU / 内存字段降级为 `None`，不影响接口。

### 2.2 `routers/models.py`

`GET /api/models` 在原 `gpu` 字段外，新增顶层 `cpu`、`memory`：

```json
{
  "gpu": { "available": true, "name": "NVIDIA GeForce RTX 3080", "total_mb": 20480, "used_mb": 560, "percent": 2.7, "util": 12.0 },
  "cpu": { "percent": 2.7, "cores": 32 },
  "memory": { "total_mb": 65081, "used_mb": 16748, "percent": 25.7 }
}
```

### 2.3 依赖

`requirements.txt` 新增 `psutil>=7.0`（轻量库；GPU 仍走 nvidia-smi 子进程，不引入 torch / CUDA 运行时）。

## 3. 前端改动

- `types/index.ts`：`GpuInfo` 增加 `util`；新增 `CpuInfo`、`MemoryInfo`；`ModelsResponse` 增加 `cpu`、`memory`。
- `stores/model.ts`：state 增加 `cpu`、`memory`，`refresh()` 同步下发字段。
- `components/ModelSidebar.vue`：左侧面板标题由"GPU 状态"改为"**状态**"，分三块展示：
  - GPU：名称、显存 已用/总量、显存占用百分比；
  - CPU：占用百分比；
  - 内存：已用/总量、占用百分比。
- `components/AppHeader.vue`：顶部状态栏在 GPU 就绪/不可用胶囊后，追加 `CPU 占用%`、`内存占用%` 两个简显胶囊；`gpuOk` 改为依据 `gpu.available` 判断。

## 4. 验证

- 后端 `compileall` 通过；前端 `npm run build`（含 vue-tsc 类型检查）通过。
- 临时实例 `GET /api/models` 实测：RTX 3080 20480MB、CPU 32 核、内存 65081MB，字段齐全。
- 后端按 5s 轮询刷新状态（侧边栏 / 顶部栏既有定时器不变）。

## 5. 说明

- GPU 显存与利用率来自 nvidia-smi，反映整机 GPU 占用；进程内不做 torch 显存统计。
- 若机器无 NVIDIA 驱动，GPU 显示"不可用"，CPU / 内存仍正常展示。
