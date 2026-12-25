"""Localizable UI strings for pywing's bundled updater window.

English and Simplified Chinese mirror mygo's updater wording (MIT), using
``{app}``, ``{version}``, ``{current}``, ``{done}`` and ``{total}`` placeholders.
"""

from __future__ import annotations

import locale
import os

STRINGS: dict[str, dict[str, str]] = {
    "en": {
        "title": "Software Update",
        "menu_item": "Check for Updates…",
        "checking": "Checking for updates…",
        "cancel": "Cancel",
        "ok": "OK",
        "up_to_date": "You’re up to date!",
        "up_to_date_message": "{app} {version} is currently the newest version available.",
        "unavailable": "Updates Unavailable",
        "unavailable_message": "{app} cannot update itself where it is installed.",
        "development_build": "Development builds do not update themselves.",
        "error": "Update Error!",
        "check_error": "An error occurred while checking for updates. Please try again later.",
        "install_error": "An error occurred while installing the update. Please try again later.",
        "available": "A new version of {app} is available!",
        "available_message": "{app} {version} is now available—you have {current}. Would you like to install it now?",
        "release_notes": "Release Notes:",
        "no_notes": "No release notes provided.",
        "automatic_downloads": "Automatically download and install updates in the future",
        "skip": "Skip This Version",
        "remind_later": "Remind Me Later",
        "install": "Install Update",
        "downloading": "Downloading update…",
        "progress": "{done} of {total}",
        "installing": "Installing update…",
        "ready": "Ready to Relaunch",
        "ready_message": "{app} {version} is downloaded and ready to install.",
        "later": "Later",
        "relaunch": "Relaunch Now",
    },
    "zh-CN": {
        "title": "软件更新",
        "menu_item": "检查更新…",
        "checking": "正在检查更新…",
        "cancel": "取消",
        "ok": "好",
        "up_to_date": "已是最新版本！",
        "up_to_date_message": "{app} {version} 是目前可用的最新版本。",
        "unavailable": "无法更新",
        "unavailable_message": "{app} 无法在当前安装位置自行更新。",
        "development_build": "开发版本不会自行更新。",
        "error": "更新出错！",
        "check_error": "检查更新时出错，请稍后再试。",
        "install_error": "安装更新时出错，请稍后再试。",
        "available": "{app} 有新版本可用！",
        "available_message": "{app} {version} 现已推出，你当前的版本是 {current}。要现在安装吗？",
        "release_notes": "更新说明：",
        "no_notes": "此版本未提供更新说明。",
        "automatic_downloads": "以后自动下载并安装更新",
        "skip": "跳过这个版本",
        "remind_later": "稍后提醒我",
        "install": "安装更新",
        "downloading": "正在下载更新…",
        "progress": "{done} / {total}",
        "installing": "正在安装更新…",
        "ready": "可以安装了",
        "ready_message": "{app} {version} 已下载并校验完成，安装后将自动重启。",
        "later": "稍后",
        "relaunch": "重启并安装",
    },
}


def resolve_language(language: str = "auto") -> str:
    clean = (language or "auto").strip().lower().replace("_", "-")
    if clean in {"en", "en-us", "en-gb"}:
        return "en"
    if clean in {"zh", "zh-cn", "zh-hans", "zh-sg", "zh-hant", "zh-tw", "zh-hk"}:
        return "zh-CN"
    if clean != "auto":
        raise ValueError("language must be 'auto', 'en', or 'zh-CN'")
    loc = (locale.getlocale()[0] or "").lower()
    env = (os.environ.get("LC_ALL") or os.environ.get("LANG") or "").lower()
    combined = f"{loc} {env}"
    return "zh-CN" if ("zh" in combined or "chinese" in combined) else "en"


def strings_for(language: str) -> dict[str, str]:
    table = STRINGS.get(language) or STRINGS["en"]
    merged = dict(STRINGS["en"])
    merged.update(table)
    return merged
