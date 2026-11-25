# Skill: AASDS-001 通用文旅数字画册出版皮肤 (editorial_lookbook)

## 触发条件
当用户要求“用 AASDS-001 出版底座生成文旅画册、研学手册、节庆特刊或双模式杂志网页”时调用。

## 标准 CLI 调用命令
    python scripts/editorial_lookbook_skin.py --data <数据JSON路径> --out <输出目录> [--media-dir <本地实景照片目录>] [--feishu]

## 输入 JSON 规范
- publication_meta: {"publication_id": "...", "brand_code": "MACAO 2026", "title": "...", "subtitle": "...", "cover_image": "可选封面图文件名"}
- sources: [{"source_id": "唯一信源ID", "name": "权威出处名称"}]
- events: [{"event_id": "01", "season": "春季", "title": "...", "title_en": "...", "date_range": "...", "district": "...", "category": "...", "admission": "...", "highlight": "...", "image": "可选本地照片文件名", "source_ref": "必须匹配sources中的source_id"}]
