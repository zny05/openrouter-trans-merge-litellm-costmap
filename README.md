# OpenRouter + LiteLLM 模型价格表

桌面程序从 OpenRouter 和 LiteLLM 官方来源下载最新公开模型数据，转换并合并为 LiteLLM 格式。无需 API 密钥或第三方 Python 包。

## Windows 桌面版

双击 `dist\OpenRouter-LiteLLM-Manager-v2.1.0.exe` 启动，无需安装 Python。默认保存目录为可执行文件所在文件夹，也可自行选择其他目录。界面的“已存在”仅表示本地文件存在，不代表它一定是最新版本。

- **更新获取合并**：联网重新下载两个来源，转换并合并。
- **直接合并**：不联网，使用所选目录的 `openrouter-models.json` 和 `model_prices_and_context_window.json`，检查格式后转换 OpenRouter 数据并合并。支持 OpenRouter 原始响应、模型数组和已转换的 OpenRouter 模型映射；原始响应如包含分页信息，将检查是否完整。无法识别、损坏或不完整的数据会报错，不会尝试凭空修复。LiteLLM 文件须为 LiteLLM 模型映射。
- 单独下载按钮只更新对应的原始文件，不会更新合并文件。

直接合并不会修改两个输入文件；会写入 `openrouter-litellm.json` 和 `model_prices_and_context_window-merged.json`，如已存在会询问覆盖。下载或写入期间请等待操作完成后再关闭程序。

## 源码运行

需要 Python 3.12 和 Tkinter。在 Windows PowerShell 中：

```powershell
python .\costmap_app.py
```

默认保存到脚本所在文件夹，也可以选择其他已有文件夹。如目标文件已存在，程序会先询问是否覆盖；下载和转换成功后才开始写入文件。网络错误、数据错误和写入错误会显示在界面中。写入过程中如果发生错误，已经写入的文件不会自动回滚，请重新运行。

程序创建四个文件：

| 文件 | 内容 |
|---|---|
| `openrouter-models.json` | OpenRouter 原始模型数据；分页时为所有页面的数据汇总 |
| `model_prices_and_context_window.json` | LiteLLM 官方原始模型映射 |
| `openrouter-litellm.json` | 转换为 LiteLLM 格式的 OpenRouter 模型 |
| `model_prices_and_context_window-merged.json` | 合并后的 LiteLLM 格式模型映射 |

项目中已有的旧程序和旧快照不会自动删除或修改；不要选择存有不想覆盖的同名文件的目录。

## 数据与转换

- OpenRouter 使用 [公开模型目录](https://openrouter.ai/docs/api_reference/models) `GET /api/v1/models?output_modalities=all`，不限制输出模态。程序检查 `total_count` 和分页，并在数量变化、重复或不完整时中止；这是公开目录，不包含仅特定 API 密钥可见的模型。
- LiteLLM 下载 [GitHub main 分支原始文件](https://github.com/BerriAI/litellm/blob/main/model_prices_and_context_window.json)。
- 转换后的键为 `openrouter/` 加完整 OpenRouter 模型 ID；价格按源数据的单位映射，动态路由的负价格及未知字段省略。具体映射见 `convert_to_litellm.py`。
- 模型类型根据目录中的输出模态和聊天端点推断；无法识别的类型不写 `mode`。零上下文及未公布的输出上限不会当作有效 token 限额。
- 合并时，非冲突的 LiteLLM 条目原样保留；同名键使用 OpenRouter 转换后的整条记录，可能不包含原 LiteLLM 条目的额外字段。完整原始 LiteLLM 文件仍会单独保存。
- 模型级数据只提供基础价格和能力信息，条件价格、供应商差异及无法直接映射的字段仍保留在原始 OpenRouter 文件中；例如 rerank 的 `request` 可能按搜索单位计费，因此不转换为按请求价格。此文件不保证覆盖所有实际计费条件。部分非聊天模型或多端点模型的 LiteLLM 类型可能需要人工核对。

## 测试

```powershell
python -m unittest test_costmap_app test_costmap_builder test_litellm_converter_gui -v
```

测试无需网络；旧测试中依赖旧本地快照的案例在快照不存在时跳过。

## 打包 Windows 可执行文件

安装 PyInstaller 后，在 Windows 下运行：

```powershell
python -m PyInstaller --noconfirm --onefile --windowed --name OpenRouter-LiteLLM-Manager-v2.1.0 --icon "$PWD\app_icon.ico" --add-data "$PWD\app_icon.ico;." --distpath .\dist --workpath .\build\OpenRouter-LiteLLM-Manager-v2.1.0 --specpath .\build\OpenRouter-LiteLLM-Manager-v2.1.0 .\costmap_app.py
```

此命令生成 `dist\OpenRouter-LiteLLM-Manager-v2.1.0.exe`；打包环境需要安装带 Tkinter 的 Python。`app_icon.ico` 是由提供的 `favicon.ico` 规范化生成的多尺寸 Windows 图标；源码运行和打包均需保留该文件。重新打包会覆盖同名可执行文件。
