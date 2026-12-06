# 照片老师 · Photo Teacher

> 给照片下结论之前，先给出可以核对的数字。

![python](https://img.shields.io/badge/python-3.10%2B-blue)
![status](https://img.shields.io/badge/status-v0.1.1%20alpha-orange)
![license](https://img.shields.io/badge/license-MIT-green)

![同一张照片，两种说法](assets/why.png)

大多数「AI 照片点评」是猜的：它说“曝光有点问题”，你没法验证，也没法据此调参数。

这个项目反过来做：**先测量，再用规则下结论，最后才让语言模型说人话。**
每条结论都能指回事实表里的一个数字。

---

## 它和别的工具有什么不同

| | 常见 AI 点评 | 照片老师 |
|---|---|---|
| 过曝 | “有点过曝” | 削顶占比 **2.31%**（阈值 2%，依据：高光裁切即信息丢失） |
| 模糊 | “画面不够清晰” | 清晰度 **19.2**（硬底线 40，实测虚焦 19~28、清晰 130+） |
| 暗调新闻照 | 判“欠曝，不合格” | 判 **取舍**：技术欠曝，命中豁免「新闻纪实暗调」，不判缺陷 |
| 判错了 | 无法察觉 | 自己标 **存疑**，不下结论 |

三种结论：

- **缺陷**　技术指标越界，且没有风格豁免
- **取舍**　技术指标越界，但符合某个题材的表达惯例（会引用豁免条目）
- **存疑**　数据不足或场景特殊，**宁可不下结论**

---

## 现在能做什么（v0.1.1）

| 能力 | 状态 |
|---|---|
| 测量 13 项指标 + 读 EXIF（机身、镜头、焦距、光圈、快门、ISO） | ✅ |
| 三态诊断（缺陷／取舍／存疑），证据全部指向事实表 | ✅ |
| 归因：区分“手抖”与“对焦没合上”（比较快门与安全快门） | ✅ |
| Markdown 报告（结论 + 逐条证据 + 阈值出处 + 数据缺失清单） | ✅ |
| 参数包：一键分享 / 一键导入（脱敏、校验、去重） | ✅ |
| 记忆：上次目录、场景、窗口位置 | ✅ |
| 三档报告（爱好者 / 职业 / 新手） | 🚧 进行中 |
| 网页 Demo | ⬜ 未开始 |

**现在还不能做的**：不判断构图好不好、不评价色彩风格、不做人脸、不管理相册、不训练自己的模型。

---

## 下载即用（Windows）

不想装 Python，可以直接用打包好的 `照片老师.exe`（约 80 MB）：

```
双击 → 添加照片 → 开始检查 → 右边看报告
```

首次启动约 4 秒（单文件要先解压），之后正常。
**不需要联网，所有计算都在本地。**

工程里还附了 `照片老师-参数包.exe`，专门做参数包的分享与导入。

## 安装（从源码运行）

```bash
pip install -r requirements.txt
```

需要 Python 3.10+。Windows 上 `opencv-contrib-python` 自带 BRISQUE，无需额外编译。

## 界面

![主界面](assets/main_gui.png)

```bash
python gui_main.py      # 主界面：左边列表，右边报告
python gui_params.py    # 参数包：一键分享 / 一键导入
```

主界面里：
- 左边是列表，**结论用颜色区分**（缺陷淡红、取舍淡黄、存疑淡蓝、正常白）
- 右边直接显示报告，**不用另开记事本**
- 双击某一行 → 用系统看图软件打开原图
- 「导出全部报告」把每张的 Markdown 存到同一目录

装 `tkinterdnd2` 后可以直接把照片拖进窗口：
```bash
pip install tkinterdnd2
```

## 用法

```bash
# 单张检查，输出 Markdown 报告
python cli.py 照片.jpg

# 只要事实表（JSON，给别的程序用）
python cli.py 照片.jpg --json

# 用自己的阈值
python cli.py 照片.jpg --thresholds 我的阈值.yaml

# 写到文件
python cli.py 照片.jpg --out 报告.md

# 主界面（列表 + 报告）
python gui_main.py

# 参数包窗口（分享 / 导入）
python gui_params.py
```

## 示例输出（节选，真实运行结果）

```
**结论：缺陷 虚焦**

### ❌ 虚焦（缺陷／high）
- 证据：清晰度 2.2　最锐区块 1.7　硬底线 40　放大嫌疑 66%
- 阈值：focus_blur_hard = 40，合理区间 35~45
        依据：实测 251 张截图，虚焦组 19~28，清晰组 1500~3200
- 成因：快门 1/15s 慢于安全快门 1/35s，符合手抖特征

## 事实表
| 项 | 值 | 说明 |
| 平均亮度 | 114.98 | 灰度均值 0~255 |
| 削顶占比 | 0.00% | 灰度 ≥254，信息已丢失 |
| 清晰度 | 2.1 | 拉普拉斯方差，短边缩到 512 |
| 机身 | ILCE-7M4 |  |
| 快门 | 1/15s |  |
| 光圈 | f/1.8 |  |
```

---

## 设计原则（这些不能破）

1. **事实层只输出数字**，不允许出现形容词。
2. **每条结论必须能指回事实表**，指不回去就不许说。
3. **阈值必须有来源**（论文 / 实测 / 行业惯例），并标注合理区间与反例。
4. **读不到的字段登记为 `unknown`**，后面的层不许瞎猜。
5. **允许“存疑”**，宁可不下结论也不硬判。
6. **风格豁免是有限的**：暗调可以欠曝，但不能糊、不能裁切。

### 阈值长什么样

阈值不是一个数字，而是一个对象：

```yaml
focus_blur:
  value: 60
  range: [50, 70]              # 单点必错，区间才诚实
  basis: 拉普拉斯方差，短边归一化到 512 后的经验阈值
  sources:
    - type: paper
      ref: Pech-Pacheco et al. (2000), Diatom autofocusing
    - type: measure
      ref: 实测 251 张，虚焦组 19~28，清晰组 1500~3200
  confidence: 中
  caveat: 草地树叶方差天然高，可能掩盖轻微虚焦
```

## 参数包：用户自己长出来的数据

系统最实用的建议是“同场景别人怎么拍”，这类数据不能爬，只能由用户自愿提供。

**分享时强制脱敏**：GPS、机身序列号、精确时间（只到年月）、原文件名——一律丢弃。

**导入时强制校验**：ISO 25~409600、光圈 0.6~64、快门必须能解析、机身不可缺；
不合格的条目拒收，同组合去重。实测拦截了 `ISO 999999999`、光圈 `0.1`、快门 `"abc"` 等脏数据。

---

## 已知限制（先看这个，别当成万能）

- **不评价构图与色彩**：那是审美判断，本项目只做可测量的部分
- **放大图会降低可信度**：系统会标“存疑”，但不会替你还原
- **截图与微信传图没有 EXIF**：相关归因会跳过，并在报告里写明缺失
- **阈值是当前证据下的最佳猜测**，不是真理；有区间，就有争议
- **v0.1.x 是 alpha**，不建议用于正式交付流程

## 路线图

- [x] v0.1　测量层 + 事实表 + 三态诊断 + 报告
- [x] v0.1.1　参数包（分享/导入）+ 记忆
- [ ] v0.1.2　三档报告（A/B/C）+ 补指标（地平线、主体位置、白平衡偏移）
- [ ] v0.2　网页 Demo + 知识库骨架（20 支镜头）
- [ ] v0.2.1　资讯源（RSS 白名单，只显示标题与摘要）
- [ ] v0.3　判别模型替代硬阈值（约 500 张标注）
- [ ] v0.4　教学闭环：处方 + 练习卡 + 验收
- [ ] v1.0　benchmark 公开打分 + 社区试运行

## 参与

- **报问题**：请附上照片的 EXIF 与报告截图（**先擦掉 GPS**）
- **提知识**：`knowledge/` 下的条目欢迎 PR，但**必须写来源**，无出处的不合并
- **提判据**：觉得某条阈值不对，请说明依据（论文 / 实测分布 / 行业惯例）

## 许可与免责

MIT。`knowledge/` 中的知识条目请保留来源字段。

这是辅助工具，**不替代摄影师判断**。每条结论都给了证据，请自行核对。

---

## English (short)

**Photo Teacher** — a photo-critique engine that measures before it speaks.

Every claim points back to a number: clipping ratio, Laplacian sharpness, EXIF exposure,
and a threshold file where each value carries its sources, a plausible range, and a caveat.

Three verdicts instead of two: **defect**, **tradeoff** (deliberate style, e.g. low-key
photojournalism), and **unsure** (we refuse to guess).

Alpha (v0.1.1). Measurement + tri-state diagnosis + Markdown report + EXIF param packs.
No composition aesthetics, no face, no photo management, no model training.
