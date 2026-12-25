
# 抠图模式与 koutu LoRA 实装

## 一、结论

抠图工作台已上线：`/workspace/koutu`，布局与「图像精修」一致，保留框选标注，模型固定 `qwen-image-2.1-koutu`（官方 base 20 步 + koutu LoRA 直挂）。端到端实测通过：

| 项 | 结果 |
| --- | --- |
| LoRA 挂载 | `(448 / 448) LoRA tensors have been applied` |
| 20 步耗时 | 采样 100.18s，整任务 109.2s（1024²，带参考图） |
| 输出 | `outputs/20261225_113223/output_01.png`，RGBA，透明占比 79.9%，alpha_min=0 |
| 抠图质量 | 厨房场景红苹果：主体与叶子完整保留，背景与桌面被彻底去除，边缘干净 |

## 二、实现要点

1. **配置**：`config.yaml` 新增 `qwen-image-2.1-koutu`（`hidden: true`，不进其它页面模型下拉），`diffusion` 用官方 base `qwen_image_2.1-Q8_0.gguf`，`lora_dir: qwen-image2.1/loras`，`lora: koutu_qwen2.1_v1_c1-st5000:1.0`，steps 20 / cfg 2.5 / flow_shift 3 / diffusion_fa true。
2. **CLI 层**：`utils/sd_cpp_util.py` 增加 `lora_dir` / `lora`，命令追加 `--lora-model-dir`，prompt 前缀拼 `<lora:名字:权重>`；`utils/qwen_21_gguf_util.py` 透传这两个参数。
3. **透明通道**：`utils/image_alpha.py`（新）——若模型已有真 alpha（alpha<240 占比 >3%）直接沿用；否则从四角与四边中点 flood fill 标记"与边缘连通的背景"，只吃背景不吃主体内部白色（白床垫、白鞋不会被掏空），alpha 羽化 2px，并用背景中位色做去白边（`F=(C-(1-a)B)/a`）。
4. **服务**：`qwen_service.koutu()` 用原图（或红框标注图）作为参考图走 `edit_image`，产出白底 PNG 后就地转透明，日志记录透明占比。
5. **路由**：`POST /api/tasks/koutu`，表单字段 `prompt`(可空，空则用默认白底指令) / `image` / `mark` / `marks` / `num_inference_steps` / `seed` / `cutout_thresh`(16) / `cutout_feather`(2) / `model`；`execute_task` 增加 `koutu` 分支。
6. **前端**：`KoutuView.vue` 由 `RefineView.vue` 派生，改 MODEL_ID/STEPS、`submit()` 走 `api.submitKoutu`、历史按 `type=koutu` + `mode=koutu` 过滤；`WorkspaceView` 加「抠图」tab、`router` 加 `/workspace/koutu`、`TaskType` 加 `'koutu'`、i18n 三语补 `koutu.*`。
7. **画布**：`.canvas` 与历史缩略改棋盘格底，透明区域一眼可见。

## 三、设计取舍

- **标注不进参考图**：红框若作为参考图输入，会被模型当作画面内容画进白底素材；因此标注只作为文字指令（`① 主体描述`）与 `marks.json` 存档，参考图始终用原图。
- **提示词可留空**：空值时前端与后端都兜底为「主体完整居中，纯白背景，边缘干净，无投影与杂色，商品摄影」。
- **不做像素级保留**：这是生成式抠图（重绘白底再分离），不是分割。主体形态会轻微重塑，纹理与颜色保持同源；要求像素级一致应走分割模型而非本方案。

## 四、可调参数（出问题先动这两个）

| 参数 | 默认 | 调整方向 |
| --- | --- | --- |
| `cutout_thresh` | 16 | 背景有噪点/渐变吃不掉 → 调大（20~30）；主体边缘被吃掉 → 调小（8~12） |
| `cutout_feather` | 2.0 | 边缘发硬 → 加大（3~4）；边缘发灰 → 减小或设 0 |

## 五、已知限制

- 白色主体与白底融合时，模型本体输出边界也可能糊；alpha 后处理无法补出模型没画出的轮廓（对照实验：原生 20 步无 LoRA 只能抠出 13.6% 的背景，挂 LoRA 后 76%+）。
- 半透明/毛绒/烟雾类主体抠不干净，属 flood fill 方法本身的局限。
- 参考图会走视觉塔编码，比纯文生图慢（1024² 约 100s vs 62s）。
