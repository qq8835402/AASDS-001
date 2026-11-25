# Skill: AASDS-001 通用文旅数字画册出版皮肤 (editorial_lookbook)

## 触发条件
当用户要求“用 AASDS-001 出版底座生成文旅画册、研学手册、节庆特刊或双模式杂志网页”时调用。

## 标准 CLI 调用命令
    python scripts/editorial_lookbook_skin.py --data <数据JSON路径> --out <输出目录> [--media-dir <本地实景照片目录>] [--feishu]

## 零记忆同步盘工作台
- 工作台入口：`D:\坚果云\AASDS工作台`，双击“启动自动监听工作台.bat”持续监听，或双击“立即扫描一次出画册.bat”扫描一次。
- 将稿件（docx/txt/md）和照片放入 `01_扔这里_自动出画册`。根目录的文件组成一个任务；每个一级子文件夹是独立任务，同一任务内的文件名须唯一。
- 内容稳定后按稿件和照片的 SHA-256 指纹去重；补图或改稿会产生新版本。成品保存在 `02_成品输出`，运行日志和指纹状态保存在 `99_处理日志`。
- 缺图使用矢量占位并生成待复核提示词，不会自动生成 AI 图片；发布前须人工核对事实、照片对应和版权。
- 同步完成后再投递；稳定检测不保证云端同步完成。本机扫描锁不跨电脑，单个同步工作台只能在一台机器运行处理器。
- 监听 CLI：`.venv\Scripts\python.exe scripts\workspace_watcher.py --once` 或 `--watch`；`--workspace` 可指定隔离测试目录。

## 稿件预处理入口
- `scripts/inbox_preprocessor.py` 接收 `--input <稿件文件或目录>`、`--photos <照片目录>`、`--out <输出目录>`，可选 `--title`、`--publication-id`、`--feishu`、`--skip-render`。
- 默认渲染画册并输出信源、缺项与待生成视觉提示词；监听器调用该入口，不使用 `--feishu` 或 `--skip-render`。

## 本地网页控制台
- 双击当前用户桌面的“AASDS内容出版指挥官”启动，或使用 `.venv\Scripts\python.exe scripts\web_commander.py`。默认浏览器地址为 `http://127.0.0.1:8765/`；端口已占用时打开该地址，须自行确认服务可信。
- 网页支持项目名称、主副标题及多文件上传、一键生成、进度与缺项、配图候选、提示词复制和 HTTP 沙箱预览；结果保存在同步盘成品输出目录。DOCX 解析仍使用项目现有 `python-docx`。
- AI 补图上传到项目的 `ai_visuals` 目录，文件名附加 `.aiupload` 后缀以避免监听器误认实拍；目前仅存档，不自动绑定或渲染。需人工核实来源、事实、对应关系与版权。
- 控制台与监听器使用同一台电脑上的扫描锁；同步软件和其他电脑不受该锁约束。控制台与监听器可能分别生成版本，监听器不读取网页主副标题。更多使用及安全边界见 `scripts/web_commander_ui/README.md`。

## 输入 JSON 规范
- publication_meta: {"publication_id": "...", "brand_code": "MACAO 2026", "title": "...", "subtitle": "...", "cover_image": "可选封面图文件名"}
- sources: [{"source_id": "唯一信源ID", "name": "权威出处名称"}]
- events: [{"event_id": "01", "season": "春季", "title": "...", "title_en": "...", "date_range": "...", "district": "...", "category": "...", "admission": "...", "highlight": "...", "image": "可选本地照片文件名", "source_ref": "必须匹配sources中的source_id"}]
