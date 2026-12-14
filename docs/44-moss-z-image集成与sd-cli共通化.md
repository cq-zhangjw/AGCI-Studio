# 44 - MOSS-Image / Z-Image 集成与 sd-cli 链路共通化（v1.4.0）

> 状态：已实施 · 日期：2026-12-13

## 1. 背景与目标

- 模型目录由旧扁平 `models/gguf/` 调整为按模型组分组的 `models/image/<组>/...`，配置与代码同步适配。
- 依据 `MODEL_CONFIG.md`（下载 / 测试命令已自测通过）集成四个新模型，**全部仅开放文生图**：
  - `moss-image-base`（MOSS-Image Base）
  - `moss-image-sft`（MOSS-Image SFT）
  - `z-image`（Z-Image）
  - `z-image-turbo`（Z-Image Turbo）
- 把已集成的 sd-cli（`sd-cli.exe`）模型链路抽成共通实现，各模型仅在组件路径与采样参数上区分，降低后期维护成本。

## 2. 配置结构改造（`config.yaml`）

图像 CLI 分组统一为 `exe` / `model_dir` / `model_config` 三层：

- `exe`：CLI 可执行文件（绝对路径，或相对项目根）。
- `model_dir`：模型根目录（**单一目录**）；`model_config` 内所有组件路径均相对它书写子路径。
- `model_config`：逐模型独立配置，即便共用同一组件也各自书写。每个模型支持：
  - `label`：展示名；
  - `diffusion` / `llm` / `llm_vision` / `vae` / `tokenizer`：组件相对路径；
  - `steps` / `cfg`：默认采样步数与引导强度；
  - `sampler` / `flow_shift` / `sigmas`：可选采样器与 flow / sigmas 序列。
- 可选组件（`llm_vision`、`tokenizer`）留空或删除时**不做自动发现兜底**；仅必需组件缺失才判定不可用。

当前已配置的七个图像模型（`model_dir: models/image`）：

| 模型 ID | 展示名 | 步数 | CFG | 用途 |
| --- | --- | --- | --- | --- |
| `qwen-image-2.1` | Qwen-Image-2.1 | 20 | 2.5 | 文生图 / 编辑 / 融合 |
| `qwen-image-2.1-turbo` | Qwen-Image-2.1 Turbo | 8 | 1.0 | 文生图（蒸馏） |
| `flux-2-klein-9b` | FLUX.2 Klein 9B | 4 | 1.0 | 文生图 / 参考图编辑 |
| `moss-image-base` | MOSS-Image Base | 50 | 3.0 | 仅文生图 |
| `moss-image-sft` | MOSS-Image SFT | 50 | 3.0 | 仅文生图 |
| `z-image` | Z-Image | 25 | 3.5 | 仅文生图 |
| `z-image-turbo` | Z-Image Turbo | 8 | 1.0 | 仅文生图（蒸馏） |

## 3. 后端实现

### 3.1 路径与配置层

- `utils/paths.py`
  - 组件键元组加入可选的 `tokenizer`；
  - 新增 `image_model_meta(model_id)`：统一取模型展示名与采样默认值（steps / cfg / sampler / flow_shift / sigmas）；
  - `image_sampling()` 复用该 meta；`health_check()` 遍历全部组件键并区分可选组件；
  - 内置兜底 `_DEFAULTS` 与新配置对齐。
- `utils/sd_cpp_util.py`（sd.cpp 通用 CLI 封装）
  - 构造函数新增 `tokenizer` 参数并赋值；
  - `_resolve_component` 对可选组件（`llm_vision`、`tokenizer`）配置为空时返回 `None`，不再兜底猜测；
  - `_build_command` 在 VAE 之后按存在性条件追加 `--tokenizer <path>`；
  - `KNOWN_MODEL_FILES` 补入新模型权重文件名（MOSS Base/SFT、Z-Image/Turbo）。
- `utils/qwen_21_gguf_util.py`：构造透传 `tokenizer`。
- `backend/app/services/qwen_service.py`：`get_util` 读取配置组件并透传 / 覆盖 `util.tokenizer`。

### 3.2 路由与校验

- `routers/models.py`：模型列表改为**配置驱动**——遍历 `paths.image_model_configs()`，下发 `id` / `name`（label）/ `steps` / `cfg`；不再维护硬编码模型字典。
- `routers/prompt.py`：提示词优化目标模型白名单改为 `_valid_targets()` 动态集合（`auto` + 全部已配置图像模型）。
- `schemas.py`：文生图 `model` 校验正则放宽为 `^[a-z0-9][a-z0-9.-]*$`，容纳新增模型 ID。
- **编辑 / 多图融合白名单保持不变**：`routers/tasks.py` 的 `_EDITABLE_MODELS` 仍仅为 `qwen-image-2.1`、`flux-2-klein-9b`；四个新模型不进入编辑 / 融合链路。

## 4. 前端实现

- `types/index.ts`：`ModelInfo` 增加可选 `steps` / `cfg` 字段。
- `components/ModelSelector.vue`：选项优先取后端 `store.models`，显式 `props.options` 优先，再退内置兜底。
- `views/TextToImageView.vue`
  - 接入 `useModelStore`；切换模型时步数 / CFG 以后端 meta 优先、内置兜底字典次之；
  - `MODEL_IDS` 由 store 派生（无后端数据时退内置三项）；`onMounted` 触发 `modelStore.refresh()`。
- `views/HomeView.vue`
  - `MODEL_FILTERS` 由 `modelStore.models` 派生（全部 + 后端模型）；
  - `modelFromPath` 先匹配后端已知模型 ID，再按关键词兜底识别 MOSS / Z-Image 系列。
- `views/EditImageView.vue`：编辑选项维持 `EDIT_MODELS`（仅 Qwen 标准、FLUX.2），不引入新模型。

## 5. 验证结果

后端临时实例（端口 8001）逐模型 `POST /api/tasks/text-to-image`，1024×1024 各一张，全部 `succeeded`，输出 PNG 尺寸有效：

| 模型 | 状态 | 耗时（含加载） | 输出 |
| --- | --- | --- | --- |
| qwen-image-2.1 | succeeded | 63.5 s | 1024×1024 PNG |
| qwen-image-2.1-turbo | succeeded | 15.6 s | 1024×1024 PNG |
| flux-2-klein-9b | succeeded | 10.4 s | 1024×1024 PNG |
| moss-image-base | succeeded | 118.25 s | 1024×1024 PNG |
| moss-image-sft | succeeded | 117.74 s | 1024×1024 PNG |
| z-image | succeeded | 67.79 s | 1024×1024 PNG |
| z-image-turbo | succeeded | 15.73 s | 1024×1024 PNG |

- 抽查 MOSS-Image Base 招牌文字、Z-Image 山城夜景出图，构图与细节正常。
- 前端 `npm run build`（含 vue-tsc 类型检查）通过。

## 6. 说明

- 四个新模型仅文生图；不支持参考图编辑 / 多图融合。
- MOSS 系列为 50 步 + 9B 文本编码器，在 20G 显存下单次耗时明显高于蒸馏模型，属预期表现。
- 模型权重下载命令与原始自测命令见 `MODEL_CONFIG.md`；权重不随仓库分发，下载方式由使用者后续补充。
- 封装层参数与 `sd-cli.exe --help` 对齐：尺寸 `-W/--width`、`-H/--height`，种子 `--seed/-s`，引导 `--cfg-scale`，采样 `--sampling-method`，flow `--flow-shift`，sigmas `--sigmas`，视觉塔 `--llm_vision`，tokenizer `--tokenizer`。
