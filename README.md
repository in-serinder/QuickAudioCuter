# QuickAudioCuter · 快录音频

<img src="docs/icon.png" width="80" align="right" alt="icon">

> 一个常驻托盘的小工具：**按快捷键截取电脑正在播放的声音**，弹出悬浮条录制，停下去波形里剪一刀，导出 MP3 / WAV。
> 交互方式照着 Windows 截图工具（Snipping Tool）来：平时躲在托盘，按下快捷键才出现录制窗口。

![overlay](docs/overlay.png)

<p align="center">
  <img src="docs/editor.png" width="620" alt="剪辑窗口">
  <img src="docs/settings.png" width="360" alt="设置窗口">
</p>

## 特性

- **系统声音回环录制**：WASAPI loopback，录的是扬声器/耳机里正在放的声音，不需要麦克风、不需要“立体声混音”。
- **常驻待命 + 预录缓冲**：应用启动后就把回环流开着待命，按下快捷键**立刻开始**，不会丢掉开头那半秒；默认还会把按下前 1 秒的声音一起带上（0~3 秒可调，类似主机录屏的“即时回放”）。
- **全局快捷键**：默认 `Ctrl+Alt+S`，按一次开始、再按一次结束（被占用时会自动换一个可用组合键并提示）。
- **类截图工具的录制悬浮条**：置顶小窗，实时计时 + 电平表 + 停止 / 放弃，可拖动，最长录音时间可设上限。
- **波形剪辑**：录完自动打开剪辑窗口，拖动选区两端裁剪，双击全选，空格试听，一键导出。
- **格式与保存**：MP3（128/192/256/320 kbps，lameenc 编码）或 WAV（16bit PCM），自动按时间命名并去重。
- **托盘常驻**：单实例运行，关闭窗口不退出，右键菜单可剪辑上一次录音、改设置、打开保存目录。
- **零外部资源**：图标、样式全部代码生成，不依赖图片或 ffmpeg（装了 ffmpeg 则作为 MP3 兜底编码器）。

## 安装方式

### A. 安装包（推荐给普通使用）

解压 `release\QuickAudioCuter_Setup_1.0.0.zip`，双击里面的 `QuickAudioCuter_Setup_1.0.0.exe`：

- 装到 `%LOCALAPPDATA%\Programs\QuickAudioCuter`，**不需要管理员权限**；
- 可选创建桌面快捷方式、开机自启、装完立即启动；
- 卸载走「开始菜单 → 卸载 QuickAudioCuter」或「Windows 设置 → 应用 → 已安装的应用」，
  会清掉程序文件、快捷方式、开机自启和卸载登记，**不删你的录音和设置**。

静默安装（给脚本用）：
```powershell
QuickAudioCuter_Setup_1.0.0.exe --silent --dir "D:\Apps\QuickAudioCuter" [--no-desktop] [--no-autostart]
```

### B. 免安装便携版

- 单文件：`release\QuickAudioCuter-Portable-1.0.0.exe`，双击即用（首次启动会解压 1~2 秒）；
- 或解压 `release\QuickAudioCuter-1.0.0-portable.zip`，运行里面的 `QuickAudioCuter.exe`（启动更快）。

### C. 从源码运行

需要 Windows 10/11 + Python 3.9 以上。

```powershell
python -m pip install -r requirements.txt
```

> 如果 pip 下载超时，可加国内镜像：`-i https://pypi.tuna.tsinghua.edu.cn/simple`

## 运行

```powershell
python main.py        # 前台运行，便于看日志
run.bat               # 无控制台窗口，双击即可
```

启动后右下角托盘出现图标，程序开始监听快捷键。

**开机自启**：`Win+R` → 输入 `shell:startup` → 回车，把 `run.bat` 的快捷方式丢进去即可。

## 使用流程

1. 电脑上正常播放音乐 / 视频 / 会议声音。
2. 按 `Ctrl+Alt+S`（或单击托盘图标）→ 屏幕下方弹出录制条，开始录音。
3. 再按 `Ctrl+Alt+S`（或点“停止”）→ 停止并打开剪辑窗口；点 `×` 则放弃这次录音。
4. 在剪辑窗口拖动红色选区两端 → 点“试听选区”确认 → 点“保存”。

剪辑窗口快捷键：`空格` 试听 / 停止，`Ctrl+S` 保存。

> 计时从“按下之后真正开始的录音”算起；如果开了预录缓冲，文件开头会比计时多出那 1 秒（用波形可以实时看到）。

![安装程序](docs/setup.png)

## 设置（托盘右键 → 设置）

| 项目 | 说明 |
| --- | --- |
| 全局快捷键 | 点按钮后直接按新的组合键（必须含 Ctrl/Alt/Shift/Win），Esc 取消 |
| 录音设备 | 默认“系统默认扬声器（自动跟随）”；多设备时选你实际在放声音的那个 |
| 采样率 / 声道 | 44.1k / 48k，单声道或立体声 |
| 最长录音 | 不限 / 1~60 分钟，到点自动停止并进入剪辑 |
| 预录缓冲 | 关闭 / 0.5~3 秒，把按下快捷键之前的声音也录进文件 |
| 默认格式 / 码率 | MP3 或 WAV，MP3 码率 128~320 kbps |
| 保存目录 | 留空则用 `音乐/QuickAudioCuter` |
| 行为 | 录完是否自动开剪辑窗口（关掉则直接保存整段）、是否播放提示音 |

配置文件：`%APPDATA%\QuickAudioCuter\config.json`
临时录音：`%LOCALAPPDATA%\QuickAudioCuter\cache\take_*.wav`（超过 1 小时的会被自动清理）

## 目录结构

```
QuickAudioCuter/
├─ main.py                入口（含 --selftest）
├─ run.bat / build.bat    启动 / 打包脚本
├─ qac/
│  ├─ app.py              主控制器：托盘、快捷键、录音流程、单实例
│  ├─ config.py           配置读写与归一化
│  ├─ recorder.py         WASAPI 回环录音（常驻待命线程 + 预录环形缓冲 + 流式写 WAV）
│  ├─ exporter.py         WAV 读写、选区裁剪、MP3 编码、波形包络
│  ├─ hotkey.py           Win32 RegisterHotKey + Qt 原生事件过滤
│  ├─ theme.py            暗色 QSS 与代码绘制的图标
│  ├─ selftest.py         离线自检（编码链路 + 界面截图）
│  ├─ winintegrate.py     快捷方式 / 注册表 / 开机自启 / 延迟删除
│  ├─ uninstall.py        卸载流程（QuickAudioCuter.exe --uninstall）
│  └─ ui/
│     ├─ overlay.py       录制悬浮条
│     ├─ waveform.py      波形 + 选区拖拽控件
│     ├─ editor.py        剪辑窗口
│     └─ settings.py      设置对话框
├─ installer/installer_main.py   安装向导（PyInstaller 打包成 Setup）
├─ tools/
│  ├─ build_release.py    一键构建：目录版 / 便携 exe / 便携 zip / 安装包
│  ├─ smoke_flow.py       端到端录音流程测试
│  └─ make_screenshots.py 生成 docs/ 界面截图
```

## 自检 / 调试

```powershell
$env:QT_QPA_PLATFORM="offscreen"; python main.py --selftest   # 离线自检：编码链路 + 各窗口构建
python main.py --smoke        # 真实桌面冒烟：托盘 + 全局快捷键是否注册成功，3 秒后自动退出
python tools/smoke_flow.py    # 端到端：录音 → 悬浮条 → 剪辑窗口（约 5 秒，不保存文件）
python tools/make_screenshots.py   # 重新生成 docs/ 下的界面截图
```

`--selftest` 会依次验证“合成正弦波 → WAV 读取 → 波形包络 → MP3 编码 → 选区裁剪 → 剪辑窗口保存”，
并把各窗口截图写到缓存目录，最后打印通过项。

## 打包发布

```powershell
build.bat                 # 一键出全套
python tools/build_release.py app        # 只出目录版
python tools/build_release.py portable   # 只出单文件便携版
python tools/build_release.py zip        # 只出便携 zip
python tools/build_release.py installer  # 只出安装包（需要先有目录版）
```

产物（`release\`）：

| 文件 | 说明 | 体积 |
| --- | --- | --- |
| `QuickAudioCuter\` | 目录版，直接运行 `QuickAudioCuter.exe` | ~173 MB |
| `QuickAudioCuter-Portable-1.0.0.exe` | 单文件便携版（每次启动自解压） | ~71 MB |
| `QuickAudioCuter-1.0.0-portable.zip` | 上面目录版的压缩包 | ~71 MB |
| `QuickAudioCuter_Setup_1.0.0.zip` | 解压后是安装程序目录，运行其中的 `QuickAudioCuter_Setup_1.0.0.exe` | ~118 MB |

构建脚本会顺带用程序里的矢量图标生成多尺寸 `.ico`、写 exe 版本信息（版本/公司/产品名），
安装程序本身是 onedir 形态（`exe + _internal + payload`）——**故意不做成 160MB 的单文件自解压 exe**，
那种大体积自解压包很容易被卡巴斯基一类杀软直接隔离。

> 首次运行若被 SmartScreen 拦下，点「更多信息 → 仍要运行」；被杀软误报时把程序目录加入信任即可。
> 程序是未签名的个人工具，这一点无法靠打包方式完全避免。

## 常见问题

**录出来是静音？**
1. 确认设置里“录音设备”选的是**当前正在出声**的设备（比如显示器/蓝牙耳机常被忽略）。切换设备后重新打开一次设置保存即可让采集流重连。
2. 部分应用（某些播放器的 WASAPI 独占模式、带 DRM 的流媒体）会绕开系统混音，回环录不到。
3. 蓝牙耳机切到“免提/通话”模式时采样率会突变，建议先切换回音乐模式再录。

**快捷键没反应？** 组合键被别的软件占用（例如 QQ、截图工具默认占 `Ctrl+Alt+A/R`）。程序启动时会自动换一个可用组合键并弹托盘提示，也可以在设置里自定义。

**提示缺少 MP3 编码器？** `python -m pip install lameenc`，或安装 ffmpeg 并加入 PATH 后重试。

**托盘没有图标？** 程序会提示“系统托盘不可用”，请确认没有把通知区域折叠隐藏（点任务栏小箭头把它拖出来）。

**想彻底退出？** 托盘右键 → 退出（关闭剪辑窗口不会退出程序）。

**安装包被杀软删了 / 提示“文件正在使用”？** 卡巴斯基等对未签名的大体积自解压 exe 很敏感。
本项目已改为「安装向导 exe + payload 目录」的形式，扫描压力小很多；若仍被拦，请把 `release\` 或安装目录加入信任。
便携版同理，必要时改用 `-portable.zip` 里的目录版。

## 许可

[MIT License](LICENSE) © 2026 Serinder

