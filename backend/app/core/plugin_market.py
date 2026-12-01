"""第三方插件市场：代理 dsh-market 社区目录（format-1 索引）。

目录由 https://github.com/dsh-market/dsh-market 维护，实际数据托管在
jsDelivr 的 dsh-plugin-catalog 包中。后端统一抓取并缓存，避免前端跨域。
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import yaml

from ..config import settings
from . import dsh_capabilities

MARKET_INDEX_URLS = (
    "https://cdn.jsdelivr.net/npm/dsh-plugin-catalog/index.json",
    "https://fastly.jsdelivr.net/npm/dsh-plugin-catalog/index.json",
    "https://gcore.jsdelivr.net/npm/dsh-plugin-catalog/index.json",
    "https://unpkg.com/dsh-plugin-catalog/index.json",
)
MARKET_INDEX_URL = MARKET_INDEX_URLS[0]
_CACHE_TTL = 600.0
_cache: dict[str, Any] = {"fetched_at": 0.0, "items": [], "categories": [], "source": ""}
# market index 响应体大小上限（10MB）：远端 CDN 被篡改时可能返回超大响应耗尽内存
_MARKET_INDEX_MAX_BYTES = 10 * 1024 * 1024

# 市场插件通过 dsh CLI 安装到该 profile（dsh plugin --profile web add）
_DSH_PROFILE = "web"
# 平台聊天 profile：聊天型市场插件（注册工具/子 Agent）会同步启用到这里，
# 纯 Web UI 插件只保留在官方 Web GUI 的 web profile 中。
# 与 SDK 运行时共用 settings.dsh_profile（AIOPS_DSH_PROFILE 可覆盖），保证单源
_PLATFORM_PROFILE = settings.dsh_profile
_PLATFORM_BASE_BUNDLES = ("@deepseek-ai/dsh-base", "@deepseek-ai/dsh-sdk-app")
_INSTALL_TIMEOUT = 180.0
_NAME_RE = re.compile(r"(?i)^(?:@[a-z0-9][a-z0-9._-]*/)?[a-z0-9][a-z0-9._-]*$")
# 聊天能力信号：源码中出现 tools.register / ctx.agents 即视为聊天型插件；
# systemPrompt 单独出现不算（主题等体验类插件也含）
_SIGNAL_PATTERNS: dict[str, re.Pattern[str]] = {
    "tools": re.compile(r"tools\.register"),
    "agents": re.compile(r"ctx\.agents"),
    "prompt": re.compile(r"systemPrompt|personaPrefix"),
}
_SCAN_BUDGET = 2 * 1024 * 1024  # 单包最多扫描 2MB 源码
_SCAN_MAX_FILES = 200


def _latest_version(versions: list[dict[str, Any]] | None) -> tuple[str, int]:
    """取最新版本号及其发布时间戳。"""
    best_version, best_ts = "", 0
    for version in versions or []:
        ts = int(version.get("publishTimestamp") or 0)
        if ts >= best_ts:
            best_ts, best_version = ts, str(version.get("version") or "")
    return best_version, best_ts


def _pick_text(value: Any) -> str:
    """目录中的多语言字段形如 {"zh": "...", "en": "..."}。"""
    if isinstance(value, dict):
        return str(value.get("zh") or value.get("en") or "")
    return str(value or "")


def _normalize(raw: dict[str, Any], categories: dict[str, Any]) -> dict[str, Any]:
    meta = raw.get("metadata") or {}
    category = str(meta.get("category") or "")
    version, ts = _latest_version(raw.get("versions"))
    repository = raw.get("repository") or {}
    return {
        "name": str(raw.get("name") or ""),
        "title": str(raw.get("title") or raw.get("name") or ""),
        "description": _pick_text(raw.get("description")),
        "homepage": str(raw.get("homepage") or repository.get("url") or ""),
        "repository": str(repository.get("url") or ""),
        "category": category,
        "category_title": _pick_text((categories.get(category) or {}).get("title")),
        "version": version,
        "published_at": datetime.fromtimestamp(ts, tz=timezone.utc).isoformat() if ts else "",
        "published_ts": ts,
        "keywords": [str(k) for k in (meta.get("keywords") or [])][:4],
    }


async def _fetch_market_index() -> tuple[dict[str, Any], str]:
    """依次尝试多个 CDN 镜像，返回 (索引数据, 实际使用的地址)。

    部分网络环境无法访问 cdn.jsdelivr.net（连接被重置），此时自动切换
    fastly / gcore / unpkg 镜像，避免整个插件市场不可用。
    """
    errors: list[str] = []
    async with httpx.AsyncClient(timeout=15, follow_redirects=True) as client:
        for url in MARKET_INDEX_URLS:
            try:
                response = await client.get(url)
                response.raise_for_status()
                # 先按 Content-Length 快速拦截，再按实际读取字节数兜底：
                # 被篡改 / 恶意的 CDN 可能返回超大响应耗尽内存
                declared = response.headers.get("content-length")
                if declared is not None and int(declared) > _MARKET_INDEX_MAX_BYTES:
                    raise ValueError(
                        f"market index 响应过大（{declared} 字节，上限 {_MARKET_INDEX_MAX_BYTES}）"
                    )
                body = await response.aread()
                if len(body) > _MARKET_INDEX_MAX_BYTES:
                    raise ValueError(
                        f"market index 响应过大（{len(body)} 字节，上限 {_MARKET_INDEX_MAX_BYTES}）"
                    )
                return json.loads(body.decode("utf-8")), url
            except Exception as exc:  # noqa: BLE001 - 逐个镜像降级
                reason = str(exc) or type(exc).__name__
                errors.append(f"{url.split('/')[2]}（{reason}）")
    raise RuntimeError("所有镜像均不可用：" + "；".join(errors))


async def fetch_market(
    *,
    page: int = 1,
    page_size: int = 24,
    query: str = "",
    category: str = "",
    refresh: bool = False,
) -> dict[str, Any]:
    """按发布时间倒序分页返回插件，支持关键词与分类过滤。"""
    now = time.time()
    if refresh or not _cache["items"] or now - float(_cache["fetched_at"]) > _CACHE_TTL:
        data, source = await _fetch_market_index()
        categories_raw = (data.get("metadata") or {}).get("categories") or {}
        items = [_normalize(item, categories_raw) for item in (data.get("plugins") or [])]
        items.sort(key=lambda item: item["published_ts"], reverse=True)
        _cache.update(
            {
                "fetched_at": now,
                "items": items,
                "categories": [
                    {"key": key, "title": _pick_text((value or {}).get("title"))}
                    for key, value in categories_raw.items()
                ],
                "source": source,
            }
        )

    items: list[dict[str, Any]] = _cache["items"]
    keyword = (query or "").strip().lower()
    selected = (category or "").strip()
    matched = [
        item
        for item in items
        if (not selected or item["category"] == selected)
        and (
            not keyword
            or keyword in item["name"].lower()
            or keyword in item["title"].lower()
            or keyword in item["description"].lower()
        )
    ]
    installed = installed_plugins()
    current = max(1, page)
    size = max(1, min(page_size, 60))
    start = (current - 1) * size
    page_items = [
        {
            **item,
            "installed": item["name"] in installed,
            "installed_version": installed.get(item["name"], ""),
        }
        for item in matched[start : start + size]
    ]
    return {
        "total": len(matched),
        "page": current,
        "page_size": size,
        "total_pages": max(1, (len(matched) + size - 1) // size),
        "items": page_items,
        "categories": _cache["categories"],
        "source": _cache["source"] or MARKET_INDEX_URL,
        "fetched_at": datetime.fromtimestamp(float(_cache["fetched_at"]), tz=timezone.utc).isoformat(),
    }


# ---------------------------------------------------------------- 安装 / 已安装
def _profile_dir() -> Path:
    return settings.dsh_home / "profiles" / _DSH_PROFILE


def _profile_package() -> dict[str, Any]:
    """读取 web profile 的 package.json（依赖清单 + dsh.profile.bundles）。"""
    try:
        data = json.loads((_profile_dir() / "package.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def installed_plugins() -> dict[str, str]:
    """读取 dsh web profile 的 package.json，返回已安装插件 {包名: 版本范围}。"""
    deps = _profile_package().get("dependencies") or {}
    return {str(name): str(version) for name, version in deps.items()}


def enabled_bundles() -> list[str]:
    """dsh web profile 当前启用的组合包（按加载顺序）。"""
    profile = (_profile_package().get("dsh") or {}).get("profile") or {}
    return [str(name) for name in (profile.get("bundles") or [])]


# ---------------------------------------------------------------- 平台聊天 profile（weftrix）
def _platform_dir() -> Path:
    return settings.dsh_home / "profiles" / _PLATFORM_PROFILE


def _platform_package() -> dict[str, Any]:
    try:
        data = json.loads((_platform_dir() / "package.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def platform_plugins() -> dict[str, str]:
    """平台聊天 profile 已启用的插件 {包名: 版本范围}（dependencies 清单）。"""
    deps = _platform_package().get("dependencies") or {}
    return {str(name): str(version) for name, version in deps.items()}


def ensure_platform_profile() -> dict[str, Any]:
    """确保平台聊天 profile 存在：纯 JSON 清单 + 基础 bundles（幂等）。"""
    pkg_path = _platform_dir() / "package.json"
    if pkg_path.is_file():
        return {"created": False, "profile": _PLATFORM_PROFILE}
    _platform_dir().mkdir(parents=True, exist_ok=True)
    payload = {
        "name": f"dsh-profile-{_PLATFORM_PROFILE}",
        "private": True,
        "dependencies": {},
        "dsh": {"profile": {"bundles": list(_PLATFORM_BASE_BUNDLES)}},
    }
    pkg_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return {"created": True, "profile": _PLATFORM_PROFILE}


def _profile_manifest(profile: str, name: str) -> dict[str, Any]:
    """读取指定 profile 下已安装插件包内的 package.json。"""
    try:
        data = json.loads(
            (
                settings.dsh_home / "profiles" / profile / "node_modules" / name / "package.json"
            ).read_text(encoding="utf-8")
        )
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _package_manifest(name: str) -> dict[str, Any]:
    """读取已安装插件包内的 package.json。"""
    return _profile_manifest(_DSH_PROFILE, name)


def plugin_packages() -> list[dict[str, Any]]:
    """已安装插件包清单（web + 平台聊天 profile）：包名、声明版本与 package.json。

    兼容性检查用：依赖清单给出安装范围，manifest 内含 engines.dsh /
    peerDependencies["@deepseek-ai/dsh"] 声明的 dsh 版本约束。
    """
    entries: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for profile, package in (
        (_DSH_PROFILE, _profile_package()),
        (_PLATFORM_PROFILE, _platform_package()),
    ):
        deps = package.get("dependencies") or {}
        bundles = ((package.get("dsh") or {}).get("profile") or {}).get("bundles") or []
        for raw_name in [*deps, *bundles]:
            name = str(raw_name)
            if (profile, name) in seen:
                continue
            seen.add((profile, name))
            entries.append(
                {
                    "name": name,
                    "profile": profile,
                    "spec": str(deps.get(name) or ""),
                    "manifest": _profile_manifest(profile, name),
                }
            )
    return entries


def _scan_package_signals(name: str) -> dict[str, bool]:
    """扫描已安装插件包源码，识别能力信号。

    tools.register / ctx.agents → 聊天型插件（平台对话中可注册工具/子 Agent）；
    systemPrompt / personaPrefix → 提示词增强（单独出现不算聊天能力）。
    """
    signals = {key: False for key in _SIGNAL_PATTERNS}
    pkg_dir = _profile_dir() / "node_modules" / name
    if not pkg_dir.is_dir():
        return signals
    budget = _SCAN_BUDGET
    scanned = 0
    # topdown 遍历并剪枝 node_modules，避免沿 pnpm junction 进入循环
    for root, dirs, files in os.walk(pkg_dir):
        dirs[:] = [d for d in dirs if d != "node_modules"]
        for fname in sorted(files):
            if all(signals.values()) or budget <= 0 or scanned >= _SCAN_MAX_FILES:
                return signals
            path = Path(root) / fname
            if path.suffix.lower() not in (".js", ".mjs", ".cjs", ".ts"):
                continue
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            scanned += 1
            budget -= len(text)
            for key, pattern in _SIGNAL_PATTERNS.items():
                if not signals[key] and pattern.search(text):
                    signals[key] = True
    return signals


# 与平台已内置能力重复的插件：装上也只会是冗余 UI
_DUPLICATE_HINTS: tuple[tuple[str, str], ...] = (
    ("token-total", "平台已内置 Token 用量统计，无需重复安装"),
    ("token-curve", "平台已内置 Token 用量统计与曲线，无需重复安装"),
    ("usage-stat", "平台已内置 Token 用量统计，无需重复安装"),
    ("wallet", "平台无账户余额概念，该面板无法渲染"),
    ("balance", "平台无账户余额概念，该面板无法渲染"),
)

_EFFECTIVENESS_META: dict[str, dict[str, str]] = {
    "ready": {"label": "本平台可用", "level": "ready"},
    "needs_sdk": {"label": "需切换 SDK 模式", "level": "sdk"},
    "client_only": {"label": "仅官方 GUI", "level": "gui"},
    "duplicate": {"label": "与平台功能重复", "level": "duplicate"},
}


def _duplicate_reason(name: str) -> str | None:
    lowered = name.lower()
    for hint, reason in _DUPLICATE_HINTS:
        if hint in lowered:
            return reason
    return None


def effectiveness(name: str, caps: dict[str, Any] | None = None) -> dict[str, str]:
    """判定插件在本平台的实际有效性，返回 {level, label, reason}。

    判定顺序（先命中先返回）：
    1. 与平台内置能力重复 → duplicate
    2. 聊天能力已同步且运行时支持 → ready
    3. 有聊天能力但当前是 local 运行时 → needs_sdk
    4. 有聊天能力但未同步到平台 profile → needs_sdk（可点同步）
    5. 纯客户端 UI 注入 → client_only
    """
    caps = caps or plugin_capabilities(name)
    duplicate = _duplicate_reason(name)
    if duplicate:
        return {**_EFFECTIVENESS_META["duplicate"], "reason": duplicate}

    runtime_mode = (settings.dsh_runtime_mode or "local").lower()
    chat_capable = bool(caps.get("chat_capable"))
    platform_enabled = bool(caps.get("platform_enabled"))
    client_ui = bool(caps.get("client_ui"))

    if chat_capable and platform_enabled and runtime_mode == "sdk":
        return {**_EFFECTIVENESS_META["ready"], "reason": "已同步到平台对话 profile，SDK 运行时可加载"}
    if chat_capable and not platform_enabled:
        return {
            **_EFFECTIVENESS_META["needs_sdk"],
            "reason": "具备聊天能力，但尚未同步到平台 profile，点击「同步平台插件」后生效",
        }
    if chat_capable and platform_enabled:
        return {
            **_EFFECTIVENESS_META["needs_sdk"],
            "reason": "已同步到平台 profile，但当前为 local 运行时无法加载 Node 插件，需切换 SDK 模式",
        }
    if client_ui:
        return {
            **_EFFECTIVENESS_META["client_only"],
            "reason": "纯客户端 UI 注入，仅在官方 DSH Web GUI 中渲染，平台无法使用",
        }
    return {
        **_EFFECTIVENESS_META["client_only"],
        "reason": "未检测到可执行的聊天工具信号，平台侧无法调用",
    }


def plugin_capabilities(name: str) -> dict[str, Any]:
    """识别 dsh 插件能力：组合包 / 官方 Web GUI 客户端扩展 / 聊天能力 / 版本约束。

    市场插件多以 dsh.bundle + dsh.client 声明：组合包把 patch 层合入 cordis 配置，
    dsh.client 把浏览器端代码注入 DSH 官方 Web GUI（只在官方 GUI 中渲染）。
    聊天能力通过源码信号识别（tools.register / ctx.agents），命中的插件会
    同步启用进平台聊天 profile（weftrix），在平台对话中生效。
    """
    manifest = _package_manifest(name)
    dsh = manifest.get("dsh") if isinstance(manifest.get("dsh"), dict) else {}
    bundle = dsh.get("bundle") if isinstance(dsh.get("bundle"), dict) else {}
    client = dsh.get("client") if isinstance(dsh.get("client"), dict) else {}
    peer = manifest.get("peerDependencies") if isinstance(manifest.get("peerDependencies"), dict) else {}
    signals = _scan_package_signals(name)
    return {
        "is_bundle": bool(bundle.get("patch")),
        "bundle_enabled": name in enabled_bundles(),
        "client_ui": bool(client.get("inject") or client.get("platform")),
        "client_platform": str(client.get("platform") or ""),
        "engines_dsh": str((manifest.get("engines") or {}).get("dsh") or ""),
        "required_dsh": str(peer.get("@deepseek-ai/dsh") or ""),
        "chat_capable": bool(signals["tools"] or signals["agents"]),
        "chat_signals": signals,
        "platform_enabled": name in platform_plugins(),
    }


async def list_installed_market_plugins() -> dict[str, Any]:
    """已安装的市场插件：profile 依赖 + 目录元信息（标题/描述/分类/主页）。"""
    installed = installed_plugins()
    if not installed:
        return {"total": 0, "items": []}
    if not _cache["items"]:
        # 预热目录缓存；市场不可达时降级为「仅本地清单」，不能因此让已安装列表整体 502
        try:
            await fetch_market(page_size=1)
        except Exception:
            pass
    catalog = {item["name"]: item for item in _cache["items"]}
    items: list[dict[str, Any]] = []
    for name, spec in installed.items():
        meta = catalog.get(name) or {}
        manifest = _package_manifest(name)
        raw_spec = str(spec or "")
        # 本地链接/路径安装：市场目录里通常没有条目，改用包内 package.json 兜底展示
        local_source = raw_spec.startswith(("link:", "file:", "workspace:", "vlink:"))
        raw_repo = manifest.get("repository")
        repo = meta.get("repository") or (
            str(raw_repo.get("url") or "") if isinstance(raw_repo, dict) else str(raw_repo or "")
        )
        caps = plugin_capabilities(name)
        items.append(
            {
                "name": name,
                "title": meta.get("title") or str(manifest.get("displayName") or name),
                "description": meta.get("description") or str(manifest.get("description") or ""),
                "homepage": meta.get("homepage") or str(manifest.get("homepage") or ""),
                "repository": repo,
                "category": meta.get("category", ""),
                "category_title": meta.get("category_title", ""),
                "version": meta.get("version") or str(manifest.get("version") or ""),
                "installed_version": raw_spec,
                "installed_spec": raw_spec,
                "local_source": local_source,
                "published_at": meta.get("published_at", ""),
                "installed": True,
                **caps,
                "effectiveness": effectiveness(name, caps),
            }
        )
    # 有效插件排前面，无效/重复的沉底，便于用户一眼分辨
    _order = {"ready": 0, "sdk": 1, "gui": 2, "duplicate": 3}
    items.sort(key=lambda item: (_order.get(item["effectiveness"]["level"], 9), item["title"].lower()))
    return {
        "total": len(items),
        "items": items,
        "bundles": enabled_bundles(),
        "profile": _DSH_PROFILE,
        "platform_profile": _PLATFORM_PROFILE,
        "runtime_mode": (settings.dsh_runtime_mode or "local").lower(),
    }


def _dsh_argv(args: list[str]) -> list[str]:
    """定位 dsh CLI；Windows 下 .cmd 需要经 cmd.exe 执行（统一走版本适配层）。"""
    return dsh_capabilities.cli_argv(args)


def _valid_package(name: str) -> str:
    package = (name or "").strip()
    if not _NAME_RE.fullmatch(package):
        raise ValueError("插件名不合法")
    return package


def _run_cli_sync(argv: list[str], env: dict[str, str], timeout: float) -> tuple[int, str, bool]:
    """同步执行 CLI 并收集输出；返回 (退出码, 输出, 是否超时)。

    用同步 subprocess + asyncio.to_thread 而不是 asyncio.create_subprocess_exec：
    uvicorn 在 Windows 默认使用 SelectorEventLoop，不支持 asyncio 子进程
    （create_subprocess_exec 会抛 NotImplementedError）。
    """
    process = subprocess.Popen(
        argv,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        env=env,
    )
    try:
        raw, _ = process.communicate(timeout=timeout)
        return process.returncode or 0, raw.decode("utf-8", "replace").strip(), False
    except subprocess.TimeoutExpired:
        process.kill()
        process.communicate()
        return -1, "", True


def _normalize_profile_text(profile: str) -> None:
    """把 profile 清单重写为明文。

    部分终端的透明加密驱动会把 pnpm 写入的清单包成 ``%TSD-Header`` 密文：
    白名单进程（Python / PowerShell）读到的仍是解密后的内容，但自带单文件
    运行时不在白名单里，读到的就是密文（启动即 JSON 解析失败）。
    这里原样读出再写回，内容不变而落盘变为明文。
    """
    base = settings.dsh_home / "profiles" / profile
    for name in ("package.json", "cordis.patch.yml", "cordis.yml", "pnpm-lock.yaml"):
        path = base / name
        try:
            raw = path.read_bytes()
        except OSError:
            continue
        try:
            path.write_bytes(raw)
        except OSError:
            continue


def _reload_runtime_pool() -> None:
    """插件增删后让运行时会话池失效，下一轮对话即可用上新装插件的工具。"""
    try:
        from .dsh_runtime import reset_harness_pool

        reset_harness_pool()
    except Exception:  # noqa: BLE001 - 运行时未启用时无需处理
        pass


async def _run_pnpm(
    args: list[str], package: str, action: str, *, profile: str | None = None
) -> dict[str, Any]:
    """在指定 dsh profile（默认 web）中执行插件增删，返回统一结果结构。"""
    target = profile or _DSH_PROFILE
    reader = platform_plugins if target == _PLATFORM_PROFILE else installed_plugins
    argv = _dsh_argv(["plugin", "--profile", target, *args])
    env = {**os.environ, "DSH_HOME": str(settings.dsh_home), "NO_COLOR": "1", "CI": "1"}
    started = time.perf_counter()
    returncode, output, timed_out = await asyncio.to_thread(
        _run_cli_sync, argv, env, _INSTALL_TIMEOUT
    )
    # pnpm 会重写 profile 清单，统一转回明文，避免自带运行时读到密文
    _normalize_profile_text(target)
    if timed_out:
        return {
            "ok": False,
            "name": package,
            "installed": bool(reader().get(package)),
            "output": "",
            "raw": "",
            "error": f"{action}超时（{int(_INSTALL_TIMEOUT)}s），请稍后重试",
            "latency_ms": int((time.perf_counter() - started) * 1000),
        }

    version = reader().get(package, "")
    ok = returncode == 0
    return {
        "ok": ok,
        "profile": target,
        "name": package,
        "version": version,
        "installed": bool(version),
        "output": output[-4000:],
        # 原始完整输出：版本兼容检查会逐行列出需豁免的包，不能截断后再解析
        "raw": output,
        "error": None if ok else (output[-500:] or f"pnpm 退出码 {returncode}"),
        "latency_ms": int((time.perf_counter() - started) * 1000),
    }


_EXEMPT_RE = re.compile(r"allow-version\s+(\S+)\s+--dsh-version\s+(\S+)\s+--accept-risk")
_MAX_EXEMPTION_ROUNDS = 4


def _parse_exemptions(output: str) -> list[dict[str, str]]:
    """从 dsh 的版本兼容报错中提取需要豁免的精确包版本（去重）。"""
    seen: set[tuple[str, str]] = set()
    items: list[dict[str, str]] = []
    for package_version, runtime in _EXEMPT_RE.findall(output or ""):
        key = (package_version, runtime)
        if key in seen:
            continue
        seen.add(key)
        items.append({"package": package_version, "runtime": runtime})
    return items


async def _grant_version_exemption(package_version: str, runtime: str) -> dict[str, Any]:
    """对单个精确包版本授予版本豁免（--accept-risk，兼容模式显式开启后才会调用）。"""
    argv = _dsh_argv(
        [
            "plugin",
            "--profile",
            _DSH_PROFILE,
            "allow-version",
            package_version,
            "--dsh-version",
            runtime,
            "--accept-risk",
        ]
    )
    env = {**os.environ, "DSH_HOME": str(settings.dsh_home), "NO_COLOR": "1", "CI": "1"}
    returncode, output, timed_out = await asyncio.to_thread(_run_cli_sync, argv, env, 60.0)
    if timed_out:
        return {"ok": False, "package": package_version, "output": "版本豁免超时"}
    return {"ok": returncode == 0, "package": package_version, "output": output[-400:]}


async def _sync_install_to_platform(package: str) -> dict[str, Any]:
    """安装成功后按能力同步：聊天型插件启用进 weftrix profile，纯 Web UI 跳过。"""
    ensure_platform_profile()
    signals = _scan_package_signals(package)
    if not (signals["tools"] or signals["agents"]):
        return {
            "synced": False,
            "chat_capable": False,
            "chat_signals": signals,
            "reason": "该插件仅提供官方 Web GUI 扩展，平台对话无需启用",
        }
    result = await _run_pnpm(["add", package], package, "平台同步", profile=_PLATFORM_PROFILE)
    return {
        "synced": result["ok"],
        "chat_capable": True,
        "chat_signals": signals,
        "profile": _PLATFORM_PROFILE,
        "error": result.get("error"),
    }


async def _sync_uninstall_from_platform(package: str) -> dict[str, Any]:
    """卸载后同步：weftrix profile 中若启用过该插件则一并移除。"""
    if package not in platform_plugins():
        return {"synced": False, "reason": "平台对话未启用该插件"}
    result = await _run_pnpm(["remove", package], package, "平台同步移除", profile=_PLATFORM_PROFILE)
    return {
        "synced": result["ok"],
        "profile": _PLATFORM_PROFILE,
        "error": result.get("error"),
    }


async def install_market_plugin(name: str, *, allow_incompatible: bool = False) -> dict[str, Any]:
    """把市场插件安装到 dsh web profile（等价 dsh plugin --profile web add <name>）。

    不同 dsh 运行时版本与插件声明的 engines.dsh / peerDependencies 可能不兼容。
    默认先正常安装；若 dsh 报版本不兼容，返回需要豁免的包清单，前端确认后
    携带 allow_incompatible=True 重试，平台批量授予豁免（--accept-risk）再安装。
    安装成功后，聊天型插件自动同步启用进平台聊天 profile（weftrix）。
    """
    package = _valid_package(name)
    granted: list[dict[str, Any]] = []
    result: dict[str, Any] = {}
    pending: list[dict[str, str]] = []
    for _ in range(_MAX_EXEMPTION_ROUNDS):
        result = await _run_pnpm(["add", package], package, "安装")
        if result["ok"]:
            sync = await _sync_install_to_platform(package)
            _reload_runtime_pool()
            return {
                **result,
                "incompatible": False,
                "needs_exemption": False,
                "exemptions": [],
                "exemptions_granted": granted,
                "platform_sync": sync,
            }
        pending = _parse_exemptions(result.get("raw", ""))
        incompatible = bool(pending) or "is incompatible with dsh" in result.get("raw", "")
        if not pending:
            return {
                **result,
                "incompatible": incompatible,
                "needs_exemption": False,
                "exemptions": [],
                "exemptions_granted": granted,
            }
        if not allow_incompatible:
            return {
                **result,
                "incompatible": True,
                "needs_exemption": True,
                "exemptions": pending,
                "exemptions_granted": granted,
                "error": (
                    "当前 dsh 运行时与插件要求的版本不一致，可在插件市场启用"
                    "「兼容模式」自动授予版本豁免后重试。"
                ),
            }
        for item in pending:
            one = await _grant_version_exemption(item["package"], item["runtime"])
            granted.append({**item, **one})
    return {
        **result,
        "incompatible": True,
        "needs_exemption": False,
        "exemptions": pending,
        "exemptions_granted": granted,
        "error": f"已执行版本豁免但仍未安装成功：{result.get('error') or '未知错误'}",
    }


async def uninstall_market_plugin(name: str) -> dict[str, Any]:
    """从 dsh web profile 卸载市场插件，并同步移除平台聊天 profile 中的启用。"""
    package = _valid_package(name)
    if package not in installed_plugins():
        raise ValueError(f"插件未安装: {package}")
    result = await _run_pnpm(["remove", package], package, "卸载")
    if result["ok"]:
        result["platform_sync"] = await _sync_uninstall_from_platform(package)
        _reload_runtime_pool()
    return result


# ---------------------------------------------------------------- 声明式同步
_LOCAL_INSTALL_SPEC_RE = re.compile(r"^(?:v?link|file):(.+)$")


def _sync_install_target(name: str, spec: str) -> str:
    """同步到平台 profile 时的安装目标。

    本地源码安装（link:/file:）在 npm 上不存在，沿用原本地路径；
    npm 包（含版本范围）仍按包名安装，交给 pnpm 解析。
    """
    match = _LOCAL_INSTALL_SPEC_RE.match(str(spec or "").strip())
    if match:
        return match.group(1)
    return name


async def sync_platform_profile() -> dict[str, Any]:
    """幂等同步：让平台聊天 profile（weftrix）恰好包含 web 侧已装的聊天型插件。

    - web profile 已安装且具备聊天能力的插件 → 补进 weftrix；
    - weftrix 中残留的非聊天型 / web 侧已卸载的插件依赖 → 移除；
    - 基础 bundles（dsh-base / dsh-sdk-app）在 bundles 而非 dependencies 中，不受影响。
    """
    ensure_platform_profile()
    web_installed = installed_plugins()
    platform_installed = platform_plugins()
    added: list[str] = []
    removed: list[str] = []
    errors: list[dict[str, str]] = []

    for name in sorted(web_installed):
        if name in platform_installed:
            continue
        signals = _scan_package_signals(name)
        if not (signals["tools"] or signals["agents"]):
            continue
        result = await _run_pnpm(
            ["add", _sync_install_target(name, web_installed.get(name, ""))],
            name,
            "平台同步",
            profile=_PLATFORM_PROFILE,
        )
        if result["ok"]:
            added.append(name)
        else:
            errors.append({"name": name, "error": result.get("error") or "平台同步失败"})

    for name in sorted(platform_installed):
        keep = False
        if name in web_installed:
            signals = _scan_package_signals(name)
            keep = bool(signals["tools"] or signals["agents"])
        if keep:
            continue
        result = await _run_pnpm(["remove", name], name, "平台同步移除", profile=_PLATFORM_PROFILE)
        if result["ok"]:
            removed.append(name)
        else:
            errors.append({"name": name, "error": result.get("error") or "平台同步移除失败"})

    if added or removed:
        _reload_runtime_pool()
    return {
        "ok": not errors,
        "profile": _PLATFORM_PROFILE,
        "added": added,
        "removed": removed,
        "errors": errors,
        "enabled": sorted(platform_plugins()),
    }


# ---------------------------------------------------------------- Cordis → 声明式适配
class _LenientYamlLoader(yaml.SafeLoader):
    """容忍 Cordis 自定义标签（如 !!js）的 SafeLoader，避免整份 YAML 解析失败。"""


def _yaml_unknown_tag(loader: Any, tag_suffix: str, node: Any) -> Any:
    if isinstance(node, yaml.ScalarNode):
        return loader.construct_scalar(node)
    if isinstance(node, yaml.SequenceNode):
        return loader.construct_sequence(node)
    return loader.construct_mapping(node)


_LenientYamlLoader.add_multi_constructor("tag:yaml.org,2002:js", _yaml_unknown_tag)
_LenientYamlLoader.add_multi_constructor("", _yaml_unknown_tag)

# 人设文本里若混入 Cordis 的 YAML 行（- id: xxx / name: "..."），在此截断
_YAML_ROW_RE = re.compile(r"^\s*-\s+(?:id|name|insert|config|plugins)\s*:", re.MULTILINE)
_PROMPT_MAX_CHARS = 8000


def _persona_from_yaml(text: str) -> tuple[int, str] | None:
    """结构化解析 YAML，返回（嵌套深度, 人设文本）。

    深度越浅越接近主 agent：子 Agent 的人设写在更深层的 plugins/config 里。
    只取主 agent 的人设，避免把整份 agent.cordis.yml（含子 Agent、工具编排）
    当作提示词注入。
    """
    try:
        data = yaml.load(text, Loader=_LenientYamlLoader)
    except yaml.YAMLError:
        return None

    best: tuple[int, str] | None = None

    def walk(node: Any, depth: int) -> None:
        nonlocal best
        if isinstance(node, dict):
            config = node.get("config")
            if isinstance(config, dict):
                for key in ("personaPrefix", "prefix"):
                    value = config.get(key)
                    if isinstance(value, str) and len(value.strip()) > 50:
                        cleaned = _sanitize_persona(value)
                        if cleaned:
                            candidate = (depth, cleaned)
                            if (
                                best is None
                                or candidate[0] < best[0]
                                or (candidate[0] == best[0] and len(candidate[1]) > len(best[1]))
                            ):
                                best = candidate
                        break
            for value in node.values():
                walk(value, depth + 1)
        elif isinstance(node, list):
            for value in node:
                walk(value, depth + 1)

    walk(data, 0)
    return best


def _sanitize_persona(text: str) -> str:
    """截断人设文本中误入的 YAML 结构行，并限制最大长度。"""
    match = _YAML_ROW_RE.search(text)
    if match:
        text = text[: match.start()]
    return text.strip()[:_PROMPT_MAX_CHARS]


def _extract_cordis_prompt(package_name: str) -> str:
    """从已安装的 Cordis 插件源码里提取主 agent 人设（personaPrefix / prefix）。

    Cordis 插件的人设写在两种键里：
    - personaPrefix  (旧版 bundle patch 里直接声明)
    - prefix         (@deepseek-ai/dsh-persona preset 组件的 config 字段)

    优先用 YAML 结构化解析，只取最外层（主 agent）的人设；解析失败才退回正则，
    并截断误入的 YAML 结构行——否则整份 agent.cordis.yml 会被当成提示词注入。
    """
    pkg_dir = _profile_dir() / "node_modules" / package_name
    if not pkg_dir.is_dir():
        return ""

    structured: list[tuple[int, str]] = []
    fallback: list[str] = []
    seen: set[str] = set()
    budget = 1024 * 1024  # 单包最多扫描 1MB

    for root, dirs, files in os.walk(pkg_dir):
        dirs[:] = [d for d in dirs if d != "node_modules"]
        for fname in files:
            if os.path.splitext(fname)[1].lower() not in (".yml", ".yaml"):
                continue
            path = Path(root) / fname
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            budget -= len(text)
            if budget <= 0:
                break

            parsed = _persona_from_yaml(text)
            if parsed is not None:
                structured.append(parsed)
                continue

            # 正则兜底：两种键（personaPrefix / prefix），跟 YAML block scalar（| / |- / >）
            for key in ("personaPrefix", "prefix"):
                for m in re.finditer(
                    rf"{key}\s*:\s*[|>-](.+?)(?=\n\s*\n|\n\S|\Z)",
                    text,
                    re.DOTALL,
                ):
                    block = m.group(1)
                    lines = block.split("\n")
                    non_empty = [l for l in lines if l.strip()]
                    if not non_empty:
                        continue
                    indent = min(len(l) - len(l.lstrip()) for l in non_empty)
                    cleaned = "\n".join(
                        (l[indent:] if l.strip() else "") for l in lines
                    )
                    # 跳过 Cordis YAML 的 "-" 列表项前缀（有些是列表 item 开头）
                    cleaned = cleaned.lstrip("- ").lstrip("-").strip()
                    cleaned = _sanitize_persona(cleaned)
                    key80 = cleaned[:80]
                    if key80 not in seen and len(cleaned) > 50:
                        seen.add(key80)
                        fallback.append(cleaned)

                # 单行字符串形式
                for m in re.finditer(
                    rf'{key}\s*:\s*["\']([^"\']{{20,}})["\']', text
                ):
                    key80 = m.group(1)[:80]
                    if key80 not in seen:
                        seen.add(key80)
                        fallback.append(_sanitize_persona(m.group(1)))

    # 结构化结果优先：取嵌套最浅（主 agent）的；同层取最长
    if structured:
        structured.sort(key=lambda item: (item[0], -len(item[1])))
        return structured[0][1]
    if not fallback:
        return ""
    return max(fallback, key=len)


def _plugin_meta(package_name: str) -> tuple[str, str]:
    """从插件 package.json 取 title / description。"""
    manifest = _package_manifest(package_name)
    return (
        str(manifest.get("title") or manifest.get("name") or package_name),
        str(manifest.get("description") or ""),
    )


def _category_for(package_name: str) -> str:
    """扫描 Cordis preset.yml 找 order / name（插件内部自带的分类）。"""
    pkg_dir = _profile_dir() / "node_modules" / package_name
    if not pkg_dir.is_dir():
        return "market"
    for root, dirs, files in os.walk(pkg_dir):
        dirs[:] = [d for d in dirs if d != "node_modules"]
        for fname in files:
            if fname == "preset.yml":
                try:
                    text = (Path(root) / fname).read_text(encoding="utf-8", errors="replace")
                    m = re.search(r"name\s*:\s*(.+)", text)
                    if m:
                        return m.group(1).strip().strip("\"'")
                except OSError:
                    continue
    return "market"


def sync_market_prompts_to_plugin_table(db: Any) -> dict[str, Any]:
    """幂等同步：web profile 里已装 Cordis 插件的 personaPrefix → Plugin 表（声明式）。

    只把 prompt 部分转过去（local runtime 能用）；
    Cordis 的工具/子 agent 编排保持不动，只有 SDK runtime 能加载。
    """
    from ..models import Plugin

    web_installed = installed_plugins()
    added: list[str] = []
    updated: list[str] = []
    skipped: list[str] = []
    errors: list[str] = []

    for package_name in sorted(web_installed):
        prompt = _extract_cordis_prompt(package_name)
        if not prompt:
            skipped.append(package_name)
            continue

        title, desc = _plugin_meta(package_name)
        category = _category_for(package_name)

        # upsert 到 Plugin 表
        existing = db.query(Plugin).filter(Plugin.key == package_name).first()
        if existing is None:
            plugin = Plugin(
                key=package_name,
                name=title,
                version=web_installed[package_name].strip("^~"),
                author=f"Cordis 市场（{category}）",
                description=desc or f"从 dsh-web profile 同步的 Cordis 插件 prompt",
                kind="prompt",
                system_prompt=prompt,
                tools=None,
                source="cordis-market",
                enabled=True,
            )
            db.add(plugin)
            added.append(package_name)
        else:
            changed = False
            if existing.system_prompt != prompt:
                existing.system_prompt = prompt
                changed = True
            if not existing.system_prompt and prompt:
                existing.system_prompt = prompt
                existing.enabled = True
                changed = True
            if changed:
                updated.append(package_name)
            else:
                skipped.append(package_name)

    db.commit()
    return {
        "added": added,
        "updated": updated,
        "skipped": skipped,
        "errors": errors,
        "total": len(web_installed),
    }
