# Image2 Video Pipeline

`Image2 Video Pipeline` 是一个独立运行在本机的 Web 应用。它将
`storyboard.json` 和 `asset_prompts.md` 转换为图片生成任务、视频生成任务、
任务清单、下载结果及浏览器控制台。产品由本地 Python 服务和桌面浏览器 UI 组成。

## 桌面端工作流

控制台面向桌面浏览器设计。创建或选择项目后，可在项目总览中查看状态和下一步操作，
并在无需刷新页面的四个工作区之间切换：**任务**、**分镜看板**、**输出预览**和
**项目输入**。任务与日志采用分栏显示，其余工作区分别展示项目源材料、分镜状态与
生成媒体。

基础地址、固定的 APIMart 模型 ID、分辨率、并发数和闸门控制位于**高级设置**面板。
保存后的非敏感设置会应用到后续任务。API Key 必须来自环境变量或仅当前会话有效的
API Key 输入框；该输入框只保留在浏览器内存中，绝不会写入应用或项目配置。

## 启动应用

打开控制台：

```powershell
.\open_app.cmd
```

或者手动启动服务：

```powershell
python app.py
```

随后在浏览器打开 [http://127.0.0.1:8765/ui/](http://127.0.0.1:8765/ui/)。

## 命令行工作流

创建项目：

```powershell
python scripts\video_pipeline.py init-project .\projects\my_project
```

将 `storyboard.json` 和 `asset_prompts.md` 放入项目的 `input/` 目录，然后运行：

```powershell
python scripts\video_pipeline.py prepare-assets .\projects\my_project
python scripts\video_pipeline.py generate-assets .\projects\my_project --download
python scripts\video_pipeline.py prepare-videos .\projects\my_project
python scripts\video_pipeline.py generate-videos .\projects\my_project --download
python scripts\video_pipeline.py check .\projects\my_project --strict
```

## 目录说明

- `app.py`：独立应用入口。
- `config/app_config.json`：本地服务与控制台的全局默认配置。
- `scripts/local_server.py`：浏览器 UI 和任务执行使用的本地 HTTP 服务。
- `scripts/video_pipeline.py`：批量视频管线命令行工具。
- `ui/index.html`：浏览器控制台。
- `projects/`：本地项目工作目录。

## 推荐入口

- 启动浏览器控制台：`.\open_app.cmd`
- 直接启动本地服务：`python app.py`

## 配置层级

- `config/app_config.json`：服务与控制台使用的应用级默认配置。
- `projects/<name>/config/config.json`：单个项目的视频管线配置。
- 环境变量：API Key、模型和接口地址的本次运行覆盖项。

通过控制台创建的新项目会从 `config/app_config.json` 继承初始管线配置。

本地 `projects/` 内容、运行状态、日志和 `dist/` 压缩包都属于工作数据，不是发布源码。
它们与缓存、`.env` 文件一起被刻意排除在版本库和源码发布包之外。

## 打包

源码发布地址：[jqydhjft-create/2-Video](https://github.com/jqydhjft-create/2-Video)。

构建带版本号的源码包：

```powershell
python scripts\package_release.py --version 0.1.0
```

构建器会先在 `dist/` 中生成并完成结构校验，确认成功后才以原子方式替换目标压缩包。
生成的 ZIP 被忽略，不会提交到仓库。

仅对既有压缩包做结构校验，无需重新构建或解压：

```powershell
python scripts\package_release.py --verify-only dist\2-video-v0.1.0.zip
```

结构校验会检查压缩包身份、路径、条目类型、资源限制和允许的运行文件。完整发布流程还会
临时解压、编译 Python 文件，并对 `/api/health` 和 `/ui` 做启动烟测；这些启动检查不属于
`--verify-only` 的范围。
