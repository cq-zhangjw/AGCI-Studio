# stable-diffusion.cpp 用 LoRA 的完整探究：直挂、离线合并、蒸馏加速与抠图实战

> 环境：Windows 11 · RTX 3080 20G · sd-cli（stable-diffusion.cpp）commit `ea209db` · Qwen-Image-2.1 系列 GGUF
>
> 配图：正文用到两张对照图，可从项目 `outputs/_qwen_lora/` 取（`_koutu_e2e_compare.png`、棋盘预览图），发布时拖入 CSDN 编辑器即可。

## 写在前面

用 GGUF 跑 Stable Diffusion 系模型的人，迟早会撞上同一个问题：想用的 LoRA 是 safetensors，模型是量化过的 GGUF，两边对不上。stable-diffusion.cpp（下称 sd.cpp）给了两条路——运行时直挂，或者离线把 LoRA 融进权重再转 GGUF。两条路都能走通，但踩的坑完全不同。

这篇是我在一台 3080 20G 上把这两条路都走了一遍的记录：两支蒸馏加速 LoRA、一支抠图 LoRA，共三支，覆盖了 sd.cpp 用 LoRA 时最典型的几种情况——能直挂的、只能合并的、直挂直接跑不出图的、以及"LoRA 生效了但下游还得自己补一刀"的。

不是教程式的一二三，是实测过程加结论，数据都可以复现。

## 一、sd.cpp 用 LoRA 的两种方式

先把这个前提说清楚，后面所有坑都从这里长出来。

**方式一：运行时直挂。** sd.cpp 的 CLI 有 `--lora-model-dir`，再在 prompt 里写 `<lora:文件名:权重>`，推理时会逐层把 LoRA 的 `A`、`B` 矩阵乘上去：

```powershell
sd-cli.exe -M txt2img `
  --diffusion-model models\image\qwen-image2.1\qwen_image_2.1-Q8_0.gguf `
  --lora-model-dir models\image\qwen-image2.1\loras `
  -p "<lora:koutu_qwen2.1_v1_c1-st5000:1.0> 白色床垫，纯白背景" `
  --steps 20 --cfg-scale 2.5 -W 1024 -H 1024 -o out.png
```

日志里出现 `(448 / 448) LoRA tensors have been applied` 才算真的挂上了。这个数字值得盯一眼，因为它会直接告诉你键名匹配上了几个。

**方式二：离线合并。** 用 PyTorch 把 `W' = W + (B @ A) * scale` 算进原始 DiT 权重，导出 safetensors，再用 sd.cpp 的 `-M convert` 转成 GGUF。合并完的 GGUF 就是普通模型，加载时不再有任何 LoRA 开销。

两者的代价差别很实在：直挂省事、不用多占磁盘，但每次推理都要逐层 apply；合并要多一份 14GB 中间文件、多一趟转换，换来的是一次性开销归零。后面实测里，同一支 8 步 LoRA，直挂比合并慢大约 3 秒（14.28s vs 11.51s，1024²）。

## 二、直挂能不能用，取决于键名而不是 LoRA 本身

这是最容易误判的一点。我拿同一套代码挂了两个不同架构模型的 LoRA，结果差得很远：

| LoRA | 底图 | 直挂结果 |
| --- | --- | --- |
| `T2I-8steps`（Qwen-Image-2.1，PEFT） | `qwen_image_2.1-Q8_0.gguf` | **448 / 448 applied**，出图正常，14.28s |
| MOSS-Image-Edit LoRA | `MOSS-Image-Base-Q8_0.gguf` | **0 / 524**，全部丢弃，输出无变化 |

Qwen 系的 LoRA 是标准 PEFT 命名（`lora_A.default.weight` / `lora_B.default.weight`），sd.cpp 能识别并映射到 DiT 的模块路径。MOSS 的结构名对不上，sd.cpp 只会安静地把 524 个张量全丢掉——**不报错，只出图不变**。如果不是盯着日志，很容易以为是 LoRA 训练废了。

所以判断一支 LoRA 能不能直挂，最省事的办法是直接跑一次看 `applied` 计数，而不是猜。

还有个更隐蔽的情况。同一支 `Turbo-T2I-3steps`，挂到 `qwen-image-2.1-turbo-Q8_0.gguf` 上，日志说挂载成功，但**跑不出图**。基座是 turbo 二次蒸馏出来的，LoRA 训练时对齐的是另一套 sigma 轨迹，运行时不匹配就卡在那里。这类问题只能靠实测排除，看日志看不出来。

## 三、离线合并：一次把 LoRA 溶进 GGUF

合并本身不复杂，麻烦的是**底图在哪**。sd.cpp 生态里流通的是 GGUF，而 LoRA 训练时对齐的是 diffusers 分片的原始权重，两者布局不同，不能直接对着 `.gguf` 合并。

我的做法是从 HuggingFace 拉 diffusers 分片（`Qwen/Qwen-Image-2.1` 的 transformer 部分），只取 transformer，不用 text_encoder。为了不污染项目主环境，合并这件事单独丢进了一个 `.venv_merge`（torch 2.16.0+cpu，CPU 就够，14GB 权重合并大约几分钟）。

合并脚本的核心就一行矩阵运算，覆盖率比什么都重要：

```powershell
.\.venv_merge\Scripts\python.exe tools\merge_lora_into_dit.py `
  --dit-dir merge_tmp\qwen_dit `
  --lora models\image\qwen-image2.1-turbo\loras\T2I-8steps.safetensors `
  --output merge_tmp\qwen_2.1_8step_merged.safetensors --scale 1.0
# merged 228, missing 0, 14.23GB
```

`missing 0` 是好消息：DiT 有 297 个键，LoRA 有 228 个模块，`<module>.weight` 全部命中，不用改键名。如果这里出现 missing，先别急着调 `--scale`，去核对键名前缀——十有八九是训练框架的命名差异，不是权重本身有问题。

`scale` 取 1.0 对应 PEFT 的默认行为（alpha == rank）。LoRA 文件里如果 alpha 和 rank 不相等，这里要按 `alpha / rank` 折算，否则效果会偏软或过曝。

转 GGUF 很快，297 个张量 10 秒出头：

```powershell
sd-cli.exe -M convert `
  --diffusion-model merge_tmp\qwen_2.1_8step_merged.safetensors `
  -o models\image\qwen-image2.1\qwen-image-2.1-8step-Q8_0.gguf --type q8_0
```

## 四、蒸馏加速 LoRA：8 步能上，3 步不行

这组 LoRA 来自 `DiffSynth-Studio/Qwen-Image-2.1-TurTurbo`（注意 slug 就是 `TurTurbo`，写成 `-Turbo` 会 404，我在这上面浪费过一次请求）。

两个文件都是 681,699,696 字节，456 张量 / 228 模块 / rank 128：

- `T2I-8steps`：基于 Qwen-Image-2.1 训练，20 GPU·h
- `Turbo-T2I-3steps`：基于 Qwen-Image-2.1-Turbo 二次蒸馏，2 GPU·h

合并进 base 之后，1024² 的结果：

| 配置 | 采样耗时 | 质量判断 | 最终 |
| --- | --- | --- | --- |
| 原生 20 步（cfg 2.5） | 64.19s | 基线 | 保留 |
| 现有 turbo 8 步 GGUF | 23.31s | 可用 | 保留 |
| 合并 8 步（base + T2I-8steps） | **11.51s** | 细节优于原生 20 步 | ✅ 实装 |
| 合并 3 步（turbo + Turbo-T2I-3steps） | **5.34s** | 写实人像面部发柔 | ❌ 移除 |

8 步的收益是反常的：不只是快 5 倍多，木栈桥的栏杆、水面波纹、纸纹和印章这些细节，反而比原生 20 步更实。中文海报「山野茶会」「秋分 · 限量新茶」的文字也全对，没有出现常见的糊字。

3 步更快，1080×1920 只要 10.45s，中文海报同样正确。但我拿它跑写实人像时，面部和轮廓偏柔，放大看能看出"被抹过"的痕迹。按质量优先的原则，这个版本最后是删掉的——**配置块和 7.59GB 的 GGUF 一起删了**，模型列表回到 12 个。速度快不等于能上线，尤其是人像这种用户一眼就能挑出毛病的题材。

### 3 步唯一必须调的地方：sigma 调度

3 步用默认的 `flow-shift 3` 会发虚、人物轮廓重影。这是 sd.cpp 用蒸馏 LoRA 时最容易忽略的一处，因为它不报错，只是画得糊。同一 prompt 同 seed 试了三档：

| sigmas | 结果 | 耗时 |
| --- | --- | --- |
| 默认（不指定） | 发虚，边缘重影 | 5.87s |
| `1.0,0.926626,0.704534,0.0`（取 turbo 8 步前段） | 最干净 | 5.34s |
| `1.0,0.85,0.55,0.0` | 面部略糊 | 5.33s |

8 步不需要这一套，`flow_shift 3` 直接用就行。

这里有个经验：蒸馏 LoRA 的步数越少，sigma 分布对结果的影响越大。3 步的时候，训练时用的 sigma 序列基本就是"答案"，抄对了画得干净，抄错了就是一团糊。8 步还有容错空间。

## 五、抠图 LoRA：LoRA 生效了，但活还没干完

第二支是 `zhhxiongmao/koutu_qwen2.1_v1`，基座 Qwen-Image-2.1，Apache-2.0，48 张图训练 5000 步，**没有触发词**。仓库按训练步数分了五档（`c1-st1000` 到 `c1-st5000`），每档 83,943,888 字节，rank 16 / 224 模块 / 448 张量。

这支 LoRA 的价值在"白底分离"上非常明显：

| 输入 | 原生 20 步 | 20 步 + koutu LoRA |
| --- | --- | --- |
| 白床垫 | 主体与白背景几乎融在一起，轮廓模糊 | 轮廓、绗缝纹理、落地阴影都清晰可分离 |

背景四角均值 252~254、std 1.5，白得很干净。它也不强制白底，用"红苹果放在木桌上、午后阳光、温馨厨房"这种场景 prompt 照常生成正常场景图。

**但透明通道这一关，LoRA 帮不上忙。**

我一开始的预期是：sd.cpp 输出的 PNG 既然是 RGBA 四通道，那抠图 LoRA 应该能直接产出带 alpha 的图。实测打脸：

| 配置 | alpha<255 像素占比 |
| --- | --- |
| 8 步 + LoRA（seed 901，床垫 prompt） | **57.8%**，蒙版形状正好是主体 + 柔和阴影 |
| 8 步 + LoRA，换 seed 3001 / 3002 / 3003 | 0.8% / 0.1% / 0.1% |
| 20 步 + LoRA（prompt 用 "transparent background"） | 0% |
| 20 步 + LoRA（prompt 用 "pure white background"） | 0% |

也就是说：**模型只在某个 seed 下偶然吐了真 alpha，其余情况 alpha 全 255。** 而且 sd-cli 的 usage 里没有任何 alpha / transparent / 输出通道相关的开关，翻 `examples/cli/main.cpp` 也能看到写图是按 `img.channel` 走的，通道数来自 image 对象——没有可以强制开 alpha 的参数。

结论很明确：**不能等模型给 alpha，得自己补。** LoRA 负责把主体从背景里"拆清楚"，alpha 由后处理从白底反推。

后处理用的是边缘 flood fill，核心思路是只吃"和图像边界连通的背景"：

1. 从四角 + 四边中点共 8 个种子点向内 flood fill，容差 16；
2. 被标记到的像素 alpha 置 0，其余保留 255；
3. alpha 做 2px 高斯羽化；
4. 用背景中位色做去白边：`F = (C - (1-a)B) / a`。

第 1 步的"只吃连通区域"是关键。白床垫、白球鞋这类主体本身是白的，如果按颜色阈值抠，主体会被掏空；按连通性抠，主体内部和边缘不连通，就能保住。

效果对照：

| 图 | 透明像素占比 |
| --- | --- |
| 原生 20 步无 LoRA（白床垫） | 13.6%（只吃掉边缘一圈，主体和背景融合处抠不出来） |
| 20 步 + koutu LoRA（白床垫） | **76%** |
| 20 步 + koutu LoRA（厨房场景红苹果，端到端） | **79.9%**，`alpha_min=0`，主体和叶子完整，桌面与背景全去 |

最后一张是走完整任务链路跑的（上传参考图 → 视觉塔编码 → 采样 → 白底转透明），1024² 采样 100.18s、整任务 109.2s。带参考图的编辑比纯文生图慢，多出来的时间花在视觉编码上，这一点在规划耗时的时候要算进去。

## 六、踩坑清单

按遇到顺序排，都是能省几小时的那种：

1. **`TurTurbo` 不是 `Turbo`。** ModelScope / HF 的 slug 照抄，别手打。
2. **直挂失败不报错。** `applied 0 / 524` 只会安静地出原图，务必看日志里的分子和分母。
3. **挂上了也可能跑不出图。** LoRA 与基座的 sigma 轨迹不匹配时，日志一切正常，进程就是不出图。
4. **合并底图必须是 diffusers 分片。** 拿 GGUF 当底图合并不了，布局不同。
5. **`scale` 要对齐 alpha/rank。** PEFT 默认 alpha == rank 时取 1.0，否则按比例折算。
6. **3 步蒸馏必须试 sigma。** 默认 `flow-shift 3` 会糊，且不会报任何错。
7. **中文 prompt 用 `--prompt-file`。** PowerShell 命令行直传中文容易乱码，写成 UTF-8 文件再传最稳。
8. **别用 `Select-String` 接 sd-cli 的输出。** 管道会让正常完成的命令返回 exit code 1，按日志内容判断成败，别只看 `$LASTEXITCODE`。
9. **`cd` 到含空格或中文的路径要加引号。**
10. **RGBA 不等于透明。** sd.cpp 会写四通道，但 alpha 有没有内容取决于模型那次采样，别把"输出是 PNG 四通道"当成"能出透明图"。

还有一条不是 sd.cpp 的问题但很搞心态：想从 GitHub raw 拉 `src/stable-diffusion.cpp` 核对 alpha 生成逻辑，连续几次 `RemoteDisconnected`，API 那边又撞 rate limit。最后是靠 `--help` 全量翻参数 + 实测数据把结论定下来的。**能实测的别去猜源码。**

## 七、选型建议

按我这轮的经验，给一个决策顺序：

1. 先直挂跑一次，看 `applied` 计数。分子分母对得上、出图正常，就用直挂，省磁盘省事。
2. 直挂出图异常（跑不出图、质量明显偏软），改离线合并，合并后重新验证质量。
3. 蒸馏类 LoRA 先按官方步数跑，糊了再动 sigma，从 8 步的前段截取是成本最低的试法。
4. LoRA 只解决"画成什么样"，不解决"输出格式"。要透明通道、要特定通道数、要元信息，都得在工程侧补。

最后一点值得多说一句：**质量优先于速度这条在蒸馏 LoRA 上特别成立。** 3 步的 5.34s 看着很美，但人像面部一软，用户就会挑出来。8 步的 11.51s 在这个尺度上已经足够快，反而细节比原生 20 步更实——这种"又快又好"是少见的，能碰上就留着，别为了那 6 秒再往下砍。

---

项目里这套流程已经落成可复用脚本（`tools/merge_lora_into_dit.py` 合并、`utils/image_alpha.py` 白底转透明），落地记录在 `docs/66-抠图模式与koutu-LoRA实装.md`、`docs/qwen-lora-merge.md`。如果你也在 sd.cpp 上折腾 LoRA，欢迎在评论区贴你的 `applied` 计数和耗时，我们一起把这张对照表补全。

---

## 发布备注（复制到 CSDN 时删掉本节）

**备选标题**

1. sd.cpp 用 LoRA 的三次实测：直挂能成、合并更稳、3 步蒸馏千万别直接上
2. 在 stable-diffusion.cpp 上挂 LoRA：从 448/448 到 0/524，我踩过的 10 个坑
3. GGUF + safetensors LoRA 怎么合：sd.cpp 直挂与离线合并全记录

**标签建议**：stable-diffusion.cpp、LoRA、GGUF、Qwen-Image、AI 绘画、本地部署、模型微调

**分类**：人工智能 › 深度学习

**配图**（拖入 CSDN 编辑器后正文链接会自动替换为图床地址）

- 抠图对照（原图 / 透明结果）：`outputs/_qwen_lora/_koutu_e2e_compare.png`
- 透明结果棋盘预览：`outputs/_qwen_lora/_koutu_result_checker.png`
- 8 步与 20 步出图对照：`outputs/_qwen_lora/merged8.png`、`base20.png`
