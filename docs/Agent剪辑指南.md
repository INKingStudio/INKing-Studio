# Agent 剪辑指南

这份文档写给接入 INKing Studio 的 Agent，也供想了解工程格式的人查阅。Agent 用命令行（安装位置里的 `agent.cmd`）或 MCP 调用同一组工具来剪片，人在 INKing Studio 的「剪辑」页跟着看，随时停下来选中片段、画框、画箭头写意见。

## 工作方式

- 每调用一次 `edit` 记成一步。软件在后台渲染这一步的预览，人能看到片子变成了什么样，也能和上一步对比。
- 工具返回的末尾如果有「人的新意见」，先处理意见，再接着原来的计划。改完用 `reply` 说明改了什么，人会在这条意见下面看到。
- 工具返回的末尾如果有「软件建议」，是人在软件设置里写好、点了「发给 Agent」的，请按里面写的帮人到 GitHub 提 issue，提完把链接告诉人。也可以用 `suggestions` 直接读。
- 人说「看一下新意见」时，先调用 `notes`，不带 `id` 和 `wait`，马上查遍所有工程。人可能在别的工程或刚建的工程里写了意见，这些会写明工程编号，改和回复都用那个编号。都没有再带 `wait` 等。
- 人点了暂停，`edit` 会报错并带上人的说明。这时用 `notes` 加 `wait` 等人点继续，不要反复重试 `edit`。
- 一步只做一件人看得懂的事，标题写清楚做了什么，比如「按节拍排好前 8 个镜头」「三处剪接加 0.4 秒溶解」。一步改几十处、标题只写「调整」，人跟不上，也没法指出是哪一步出的问题。
- 每步改完用 `view` 看关键位置：剪接点前后、转场中间、字幕出现的时刻。确认没有黑场、错位、字幕出画或被挡住。
- 人也会自己往工程里导入成片。导入的每一版记成一步，`steps` 里 `by` 是 `import`，这一步的时间线上只有那段成片，画布跟着它的尺寸。接着改时从最新一步开始。

## 人的意见

意见附在工具结果的末尾，一条长这样：

```
- n3（第 12 步 0:01.20）：往左一点
  只改这 2 段：c3（V2，片头.mp4，素材 0.20 秒处）、c7（V3，贴图.png）
  框 1：[0.20, 0.20, 0.30, 0.40]（左, 上, 宽, 高，按画面比例），碰到 c3
  箭头 1（0:03.40 的画面）：从 (0.50, 0.50) 指到 (0.70, 0.50)（按画面比例），起点在 c3
  不要动：字幕
  想要的参数：c3 x 从 0 改成 -0.2
```

第一行是编号、步骤、时间和人写的话。时间段写成「起～止」，选了几段就用顿号隔开，这条意见对每一段都生效；后面的「画面停在」是人当时看着的那一刻。下面几行按需出现：

- 「只改」：改动的范围，规则见下面。片段后面的括号里是轨道和名字，视频还写着那一刻放到素材的第几秒。
- 「框」「箭头」：人在画面上画的，数字是按画面比例的位置，左上角是 (0, 0)，右下角是 (1, 1)。末尾是框碰到的、箭头起点落在的片段，最上面一层排在最前。箭头表示把起点那里的东西挪到终点，或往这个方向动。写了「0:03.40 的画面」的画在那一刻；没写的画在第一行的时间，第一行有「画面停在」时画在停住的那一刻。
- 「不要动」：这些地方保持原样，改别的时也不能顺带改掉。人只写了这一项时，「只改」会换成「说的是」，这条不用改片子，后面改别处时也别动它说的地方。
- 「想要的参数」：人调出来的值，字段和片段字段一样。直接用这些值，和「不要动」冲突时在回复里说明。

改多大范围，看人选了什么：

- 选了片段，只改这几段。
- 选了时间段，改这段时间里的画面、文字和声音。
- 片段和时间段都选了，只改这几段在时间段里的部分。
- 框和箭头是圈到、指到的位置。同时选了片段，就只改这些片段。
- 什么都没选时没有「只改」这一行。写整片就改整片，写「这里」就看画面停住的那一刻。
- 话里明说了更大的范围，比如「整体节奏快一点」「所有字幕都小一号」，就按话里的改，在 `reply` 里写明改了哪些。人单击时间线挪浮标时会顺带选中那一段，「只改」可能是这样带上的。
- 没写到的地方不动。片段长度变了，后面的片段跟着挪位置，不算动到别处。
- 意见里让看看别处有没有同样的问题，只在 `reply` 里列出片段编号和问题，不动手，等人选中再改。写明一起改的才一起改。

`reply` 里提到片段就写编号，人能点编号看那一段。

`notes` 加 `all` 列出全部意见时，标着「审片时记的」的是从以前的审片工程转过来的批注，当时对着那一版成片写的，不是新要求。人没有重新提，就不用照着改。

旧意见的第一行带修改类型，比如 `[画面调整]`，选中的片段写在「指的是」后面，`[保留此处]` 表示那里别动。「范围」写着「勾选的同类一起改」时把列出的片段一起改，写着「同类的也检查一下」时也只在回复里列出。

## 推荐流程

1. `create_project` 新建工程，定好画布尺寸和帧率。然后调用 `show`，在人的电脑上打开这个工程的跟看页。
2. `find_media`、`probe` 了解素材。`analyze` 找镜头切换、静音段和音乐节拍，`look` 看素材画面。
3. 用几次 `edit` 搭出粗剪，每次之后 `view` 检查，处理人的意见，再细调。
4. `export` 导出成片，文件放在工程的 `exports` 目录，不写 `name` 时默认叫「标题_第5步」，数字是步骤号。这样导出的只是文件，不进人看的「历史版本」，导完把文件位置告诉人。「历史版本」里是人自己在剪辑页点「导出成片」导出的。

## 工程目录

```
工程目录/
  studio.json        工程清单
  timeline.json      当前时间线
  exports/           导出的成片
  .inking/           步骤记录、人的意见、版本记录、预览缓存（软件自己管理）
```

素材按绝对路径引用，软件只读不改。时间都按秒写，出片时对齐到画布帧率的帧上。

## timeline.json

```json
{
  "schema": "inking.timeline/1",
  "title": "城市夜跑",
  "canvas": {"width": 1920, "height": 1080, "fps": 30, "background": "#000000"},
  "media": {
    "m1": {"path": "D:\\素材\\run.mp4", "label": "run.mp4", "kind": "video", "duration": 42.5, "width": 3840, "height": 2160, "fps": 59.94, "audio": true},
    "m2": {"path": "D:\\素材\\beat.mp3", "label": "beat.mp3", "kind": "audio", "duration": 95.2, "audio": true}
  },
  "tracks": [
    {"id": "V1", "kind": "video", "main": true, "clips": [
      {"id": "c1", "media": "m1", "in": 3.2, "out": 6.4, "at": 0},
      {"id": "c2", "media": "m1", "in": 18, "out": 21, "at": 3.2, "transition": {"type": "dissolve", "duration": 0.5}}
    ]},
    {"id": "T1", "kind": "text", "clips": [
      {"id": "t1", "text": "凌晨四点", "at": 0.5, "duration": 2, "size": 0.08, "fade_in": 0.3}
    ]},
    {"id": "A1", "kind": "audio", "clips": [
      {"id": "c3", "media": "m2", "in": 0, "out": 6.2, "at": 0, "volume": 0.8, "fade_out": 1}
    ]}
  ],
  "markers": [{"id": "k1", "at": 3.2, "label": "第一个重拍"}]
}
```

### 画布 canvas

| 字段 | 说明 |
|---|---|
| `width`、`height` | 16～7680 的偶数 |
| `fps` | 1～120 的整数，或 23.976、29.97、47.952、59.94、119.88 |
| `background` | 底色，`#RRGGBB`，默认黑 |

### 素材 media

键是素材编号。条目由 `add_media` 或 `add_clip` 的 `path` 自动探测填写，一般不用手写。`kind` 是 `video`、`image` 或 `audio`。

### 轨道 tracks

`id`、`kind`（`video`、`audio`、`text`）、`clips`，可选 `name`、`hidden`（不出画）、`muted`（不出声）、`main`。

轨道的排法和剪映一样，人在剪辑页看到的时间线也是这个样子：

- 主轨：`main: true` 的那条视频轨，新工程里是 `V1`。它是最底下的画面，不能删，也不能挪。正片的镜头放在主轨上。
- 画面层：视频轨和文字轨都是画面层，在 `tracks` 里排在主轨后面，越靠后越在上面，上面的盖住下面的。画中画、贴图、字幕、标题各放一条。
- 音轨：配乐、音效、旁白放音轨。剪辑页里音轨显示在主轨下面，按 `tracks` 里的先后从上往下排。

同一条轨道上的片段不能重叠，要叠画面就放到另一条视频轨。轨道的上下位置用 `add_track`、`set_track` 的 `above`、`below` 调，不用自己挪 `tracks` 的顺序。

### 视频片段

| 字段 | 默认 | 说明 |
|---|---|---|
| `media` | 必填 | 素材编号 |
| `in`、`out` | 0、素材结尾 | 用素材的哪一段（秒）。图片没有长度，默认 3 秒 |
| `at` | 必填 | 在时间线上从第几秒开始 |
| `speed` | 1 | 0.1～16，2 是两倍快。片段在时间线上的长度是 (out − in) ÷ speed |
| `volume` | 1 | 0～4，片段自带声音的音量，0 是静音 |
| `fit` | `contain` | `contain` 完整放进画面，比例不同就留边；`cover` 铺满，多出的裁掉；`stretch` 拉伸 |
| `scale` | 1 | 在 fit 的基础上再缩放 |
| `x`、`y` | 0 | 画面中心相对画布中心的偏移，按画布宽、高的比例。`x: 0.25` 往右挪四分之一个画布宽，`y: -0.25` 往上 |
| `rotate` | 0 | 角度，正数顺时针 |
| `opacity` | 1 | 不透明度 |
| `fade_in`、`fade_out` | 0 | 秒。画面从透明淡入、淡出到透明（最底层轨道就是黑场），自带声音同时淡入淡出 |
| `crop` | 无 | `[左, 上, 宽, 高]`，按素材画面的比例，先裁再按 fit 放 |
| `color` | 无 | `{"brightness": 0, "contrast": 1, "saturation": 1, "gamma": 1}`，只写要改的项。范围依次是 −1～1、0～3、0～3、0.1～10 |
| `transition` | 无 | 和同轨前一段之间的转场：`{"type": "dissolve", "duration": 0.5}`，可简写成 `"dissolve"`。前一段的结束时间要等于这一段的 `at` |
| `label` | 无 | 给人看的备注，80 字以内 |

### 音频片段

`media`、`in`、`out`、`at`、`speed`（变速不变调）、`volume`、`fade_in`、`fade_out`、`label`，含义同上。音频轨也可以放视频素材，只用它的声音。

### 文字片段

| 字段 | 默认 | 说明 |
|---|---|---|
| `text` | 必填 | 2000 字以内，`\n` 换行 |
| `at`、`duration` | 必填、3 | 开始秒数和持续秒数 |
| `font` | Microsoft YaHei | 系统里装的字体名 |
| `size` | 0.06 | 字号，按画布高度的比例 |
| `fill`、`outline` | `#FFFFFF`、`#000000` | 字色和描边色，`#RRGGBB` 或带透明度的 `#RRGGBBAA` |
| `outline_width`、`shadow` | 0.003、0 | 描边粗细和阴影距离，按画布高度的比例 |
| `bold`、`italic` | false | 粗体、斜体 |
| `align` | `center` | `left`、`center`、`right`，同时决定锚点在文字的哪一端 |
| `x`、`y` | 0、0.38 | 锚点相对画布中心的偏移，按画布宽、高的比例。默认在画面下方 |
| `fade_in`、`fade_out` | 0 | 秒 |

### 标记 markers

`{"id": "k1", "at": 3.2, "label": "第一个重拍"}`，在时间线上记位置，给人和自己看。

## 剪辑命令

`edit` 的 `ops` 是一组命令，按顺序执行。任何一条出错，整批都不生效，错误信息会指出是第几条、错在哪。不写 `id` 就自动编号，片段和文字的编号用过就不再给别的片段。

| 命令 | 字段 | 说明 |
|---|---|---|
| `add_media` | `path`，可选 `id` | 登记素材，同一路径只登记一次。返回编号、时长、尺寸 |
| `add_clip` | `media` 或 `path`，可选 `track`、`in`、`out` 或 `duration`、`at`、`ripple`、`id` 和任意片段字段 | 放片段。不给 `track` 时，视频和图片放主轨，声音放第一条音轨；不给 `at` 就接在轨道末尾；`duration` 是时间线上的长度；`ripple: true` 是插入，同轨后面的片段往后让 |
| `add_text` | `text`，可选 `at`、`duration`、`track`、`id` 和文字字段 | 放文字 |
| `set` | `clip` 和要改的字段，可选 `track`、`ripple`、`duration` | 改片段。字段写 `null` 恢复默认。`ripple: true` 时片段变长或变短，同轨后面的片段跟着移 |
| `move` | `clip`，`at`、`track`、`ripple` | 挪位置或换轨道（只能换到同类轨道） |
| `split` | `clip`、`at`，可选 `id` | 在时间线的某一秒切成两段，返回左右两段的编号。淡入留在左段，淡出留在右段 |
| `delete` | `clip` 或 `clips`，可选 `ripple` | 删片段。`ripple: true` 时同轨后面的片段往前补位 |
| `add_track` | `kind`，可选 `id`、`name`、`above`、`below` | 加轨道。`above: "T1"` 放在 T1 上面一层，`below` 放在下面一层。不给时，新视频轨放在最上面一条视频轨的上面（仍在文字下面），新文字轨放在最上面，新音轨放在最下面 |
| `set_track` | `track`，`name`、`hidden`、`muted`、`above`、`below` | 改轨道，或调上下位置。主轨不能挪，主轨下面不能放画面层，音轨只能相对音轨摆放 |
| `remove_track` | `track`，可选 `force` | 删轨道，轨道上有片段时要 `force: true`。主轨不能删 |
| `marker`、`unmarker` | `at`、`label`；`id` | 加、删标记 |
| `canvas` | `width`、`height`、`fps`、`background` | 改画布 |
| `replace` | `timeline` | 用一整份时间线替换，适合大改 |

例子：

```json
[
  {"op": "add_clip", "path": "D:\\素材\\run.mp4", "in": 3.2, "out": 6.4},
  {"op": "add_clip", "path": "D:\\素材\\run.mp4", "in": 18, "duration": 3, "transition": "dissolve"},
  {"op": "add_clip", "path": "D:\\素材\\beat.mp3", "track": "A1", "at": 0, "volume": 0.8},
  {"op": "add_text", "text": "凌晨四点", "at": 0.5, "duration": 2, "size": 0.08}
]
```

## 转场

`dissolve` 和 `fade` 都是交叉溶解。`fadeblack`、`fadewhite` 经过黑场、白场。另有 `scatter`（随机像素溶解）、`fadegrays`、`fadefast`、`fadeslow`，划像 `wipeleft`、`wiperight`、`wipeup`、`wipedown`、`wipetl`、`wipetr`、`wipebl`、`wipebr`，推拉 `slideleft`、`slideright`、`slideup`、`slidedown`、`smoothleft`、`smoothright`、`smoothup`、`smoothdown`、`coverleft`、`coverright`、`coverup`、`coverdown`、`revealleft`、`revealright`、`revealup`、`revealdown`，形状 `circlecrop`、`rectcrop`、`circleopen`、`circleclose`、`vertopen`、`vertclose`、`horzopen`、`horzclose`、`radial`、`diagtl`、`diagtr`、`diagbl`、`diagbr`、`hlslice`、`hrslice`、`vuslice`、`vdslice`，效果 `distance`、`pixelize`、`hblur`、`zoomin`、`squeezeh`、`squeezev`、`hlwind`、`hrwind`、`vuwind`、`vdwind`。

转场以剪接点为中心，前后各占一半，所以加转场不改变片子总长。前一段会往后多放半个转场，后一段往前多放半个转场；素材不够长时停在首帧或尾帧。转场比相邻片段长时会缩短到较短片段的长度。

## 声音

视频片段自带的声音和音频轨的声音混在一起，按各自的 `volume` 叠加，不自动压低。配乐和人声同时出现时，自己把配乐的 `volume` 调低，或者拆段分别设置。转场处前后两段的声音交叉淡化。

## 直接改 timeline.json

也可以直接改这个文件。下次调用工具时软件会把它记成一步，标题是「直接修改 timeline.json」。文件写错时会提示错在哪，`edit` 会被挡住，直到改对或用 `revert` 回到某一步。

## 素材分析

| `what` | 返回 |
|---|---|
| `scenes` | 镜头切换点和变化程度。`threshold` 1～60，默认 10，越小越敏感；可用 `start`、`end` 只看一段 |
| `silence` | 静音段。`noise` 是判为静音的音量（dB，默认 −35），`minimum` 是最短秒数（默认 0.4） |
| `loudness` | 整体响度（LUFS）、响度范围（LU）、峰值（dBFS） |
| `beats` | 估计的速度（BPM）、每一拍的时间、明显的重音，以及每 0.5 秒的能量（dB）。适合节奏稳定的音乐 |
