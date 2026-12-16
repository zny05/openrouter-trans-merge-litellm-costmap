"""Download and merge the public OpenRouter and LiteLLM catalogs."""
import json
import math
import os
import tempfile
from pathlib import Path
from urllib import error, parse, request

from convert_to_litellm import convert, price_number

OPENROUTER_URL = "https://openrouter.ai/api/v1/models"
LITELLM_URL = "https://raw.githubusercontent.com/BerriAI/litellm/main/model_prices_and_context_window.json"
FILES = (
    "openrouter-models.json",
    "model_prices_and_context_window.json",
    "openrouter-litellm.json",
    "model_prices_and_context_window-merged.json",
)
MAX_BYTES = 50 * 1024 * 1024


def parse_json(text):
    def unique_object(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"JSON 包含重复键：{key}")
            result[key] = value
        return result

    def finite_float(value):
        number = float(value)
        if not math.isfinite(number):
            raise ValueError(f"JSON 数值超出范围：{value}")
        return number

    def reject_constant(value):
        raise ValueError(f"JSON 不允许特殊数值：{value}")

    return json.loads(text, object_pairs_hook=unique_object, parse_float=finite_float,
                      parse_constant=reject_constant)


def fetch_json(url):
    req = request.Request(url, headers={"Accept": "application/json", "User-Agent": "CostMapBuilder/1.0"})
    try:
        with request.urlopen(req, timeout=60) as response:
            data = response.read(MAX_BYTES + 1)
    except (error.URLError, TimeoutError, OSError) as exc:
        raise RuntimeError(f"下载失败：{url}\n{exc}") from exc
    if len(data) > MAX_BYTES:
        raise ValueError(f"下载文件超过 50 MiB：{url}")
    try:
        return parse_json(data.decode("utf-8-sig"))
    except (ValueError, UnicodeError) as exc:
        raise ValueError(f"下载的 JSON 无效：{url}\n{exc}") from exc


def validate_models(models, seen):
    for model in models:
        if (not isinstance(model, dict) or not isinstance(model.get("id"), str)
                or not model["id"] or not isinstance(model.get("pricing"), dict)
                or not isinstance(model.get("architecture"), dict)):
            raise ValueError("OpenRouter 数据包含无效模型：需要 id、pricing 和 architecture。")
        if model["id"] in seen:
            raise ValueError(f"OpenRouter 数据包含重复模型：{model['id']}")
        seen.add(model["id"])


def fetch_openrouter(fetch=fetch_json):
    models = []
    seen = set()
    expected_total = None
    while True:
        params = {"output_modalities": "all"}
        if models:
            params.update(offset=len(models), limit=1000)
        page = fetch(OPENROUTER_URL + "?" + parse.urlencode(params))
        if not isinstance(page, dict) or not isinstance(page.get("data"), list):
            raise ValueError("OpenRouter 响应缺少 data 数组。")
        total = page.get("total_count")
        if total is not None:
            if isinstance(total, bool) or not isinstance(total, int) or total < 0:
                raise ValueError("OpenRouter total_count 无效。")
            if expected_total is not None and total != expected_total:
                raise ValueError("下载期间模型总数发生变化，请重新下载。")
            expected_total = total
        links = page.get("links")
        if links is not None and not isinstance(links, dict):
            raise ValueError("OpenRouter links 格式无效。")
        batch = page["data"]
        validate_models(batch, seen)
        models.extend(batch)
        if expected_total is not None and len(models) > expected_total:
            raise ValueError("OpenRouter 返回的模型数超过 total_count。")
        more = bool(links and links.get("next")) or (
            expected_total is not None and len(models) < expected_total
        )
        if not more:
            if not models:
                raise ValueError("OpenRouter 返回空模型列表。")
            result = dict(page)
            result["data"] = models
            return result
        if not batch:
            raise ValueError("OpenRouter 分页未完成，但返回了空页面。")


def convert_catalog(raw):
    result = {}
    for model in raw["data"]:
        normalized = dict(model)
        top = dict(model.get("top_provider") or {})
        if type(top.get("context_length")) is int and top["context_length"] == 0:
            top["context_length"] = None
        normalized["top_provider"] = top
        spec = convert(normalized)
        # A shared context window is not a documented output-token limit.
        if not (model.get("top_provider") or {}).get("max_completion_tokens"):
            spec.pop("max_output_tokens", None)
            spec.pop("max_tokens", None)
        endpoints = set(model.get("endpoints") or [])
        outputs = set((model.get("architecture") or {}).get("output_modalities") or [])
        if "/api/v1/chat/completions" in endpoints or "text" in outputs:
            mode = "chat"
        else:
            mode = next((mode for modality, mode in (
                ("embeddings", "embedding"), ("rerank", "rerank"),
                ("image", "image_generation"), ("video", "video_generation"),
                ("speech", "audio_speech"), ("transcription", "audio_transcription"),
                ("decisions", "decisions"),
            ) if modality in outputs), None)
        if mode:
            spec["mode"] = mode
        else:
            spec.pop("mode", None)
        image_output = price_number(model["pricing"].get("image_output"))
        if image_output is not None:
            spec["output_cost_per_image"] = image_output
        if mode == "rerank":
            # On rerank models OpenRouter's request price can be per search unit.
            spec.pop("input_cost_per_request", None)
        result["openrouter/" + model["id"]] = spec
    return result


def validate_official(data):
    if (not isinstance(data, dict) or not data
            or not all(isinstance(v, dict) for v in data.values())
            or not any({"litellm_provider", "mode", "alias_of"} & v.keys() for v in data.values())):
        raise ValueError("LiteLLM 文件不是有效的非空模型映射。")
    return data


def local_openrouter(data):
    if isinstance(data, list):
        models = data
    elif isinstance(data, dict) and "data" in data:
        models = data["data"]
        if not isinstance(models, list):
            raise ValueError("OpenRouter data 必须是模型数组。")
        total = data.get("total_count")
        if total is not None and (type(total) is not int or total != len(models)):
            raise ValueError("OpenRouter 本地模型数量与 total_count 不一致，数据可能不完整。")
        links = data.get("links")
        if links is not None and (not isinstance(links, dict) or links.get("next")):
            raise ValueError("OpenRouter 本地数据分页未完成或 links 格式无效。")
    elif isinstance(data, dict) and data and all(
        isinstance(k, str) and k.startswith("openrouter/") and len(k) > len("openrouter/")
        and isinstance(v, dict) and v.get("litellm_provider") == "openrouter"
        for k, v in data.items()
    ):
        return data
    else:
        raise ValueError("OpenRouter 文件格式无法识别：需要原始模型列表或已转换的 OpenRouter 模型映射。")
    if not models:
        raise ValueError("OpenRouter 本地模型列表为空。")
    validate_models(models, set())
    return convert_catalog({"data": models})


def combine(official, converted):
    conflicts = converted.keys() & official.keys()
    merged = dict(official)
    merged.update(converted)
    return merged, len(conflicts)


def merge_local(output_dir, overwrite=False, progress=None):
    directory = Path(output_dir).expanduser().resolve()
    if not directory.is_dir():
        raise ValueError(f"输出文件夹不存在：{directory}")
    sources = [directory / name for name in FILES[:2]]
    outputs = [directory / name for name in FILES[2:]]
    for source in sources:
        if not source.is_file():
            raise FileNotFoundError(f"缺少本地模型文件：{source}")
    for output in outputs:
        for source in sources:
            if output.resolve() == source.resolve() or (
                output.exists() and output.samefile(source)
            ):
                raise ValueError(f"输出文件不能与输入文件相同：{output}")
        if output.exists() and not overwrite:
            raise FileExistsError(f"文件已存在：{output}")
    if outputs[0].resolve() == outputs[1].resolve() or (
        outputs[0].exists() and outputs[1].exists() and outputs[0].samefile(outputs[1])
    ):
        raise ValueError("转换文件和合并文件不能指向同一文件。")
    report = progress or (lambda message: None)
    report("正在检查本地 OpenRouter 和 LiteLLM 文件……")
    try:
        raw = parse_json(sources[0].read_text(encoding="utf-8-sig"))
        official = validate_official(parse_json(sources[1].read_text(encoding="utf-8-sig")))
    except (ValueError, UnicodeError) as exc:
        raise ValueError(f"本地模型文件不是有效的 JSON 或 LiteLLM 模型映射：{exc}") from exc
    converted = local_openrouter(raw)
    merged, conflicts = combine(official, converted)
    report("本地格式检查和转换完成，正在保存合并文件……")
    for path, data in zip(outputs, (converted, merged)):
        write_json(path, data, overwrite)
    return len(converted), len(official), conflicts, len(merged)


def write_json(path, data, overwrite):
    path = Path(path)
    if path.exists() and not overwrite:
        raise FileExistsError(f"文件已存在：{path}")
    name = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="\n",
                                         dir=path.parent, delete=False) as handle:
            name = Path(handle.name)
            json.dump(data, handle, ensure_ascii=False, indent=2, allow_nan=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        if overwrite:
            os.replace(name, path)
        else:
            os.link(name, path)
    finally:
        if name is not None and name.exists():
            name.unlink()


def build(output_dir, overwrite=False, progress=None, fetch=fetch_json):
    directory = Path(output_dir).expanduser().resolve()
    if not directory.is_dir():
        raise ValueError(f"输出文件夹不存在：{directory}")
    paths = [directory / name for name in FILES]
    if not overwrite:
        existing = [str(path) for path in paths if path.exists()]
        if existing:
            raise FileExistsError("以下文件已存在：\n" + "\n".join(existing))
    report = progress or (lambda message: None)
    report("正在下载 OpenRouter 全部输出模态的模型列表……")
    raw = fetch_openrouter(fetch)
    report(f"OpenRouter：{len(raw['data'])} 个模型。正在下载 LiteLLM……")
    official = validate_official(fetch(LITELLM_URL))
    converted = convert_catalog(raw)
    merged, conflicts = combine(official, converted)
    report("正在保存四个 JSON 文件……")
    for path, data in zip(paths, (raw, official, converted, merged)):
        write_json(path, data, overwrite)
    return len(raw["data"]), len(official), conflicts, len(merged)
