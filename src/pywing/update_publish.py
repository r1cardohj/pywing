"""Publish signed pywing update manifests and installers to GitHub Releases.

Assets are uploaded into a draft release (binaries first, ``update-*.json`` feeds
last) and only published once every upload has completed, so
``releases/latest/download/`` never points at a half-uploaded release.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from packaging.version import Version

from pywing.fastbuild.update_feed import extract_changelog_notes
from pywing.plugins.updater import updater, updater_options_from_config
from pywing.project import load_project
from pywing.update_manifest import (
    UpdateManifestError,
    default_app_id,
    feed_filename,
    normalize_version,
    sha256_file,
    verify_manifest,
)

REPO_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})/[A-Za-z0-9._-]{1,100}$")
TAG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
ASSET_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]*$")
PLATFORM_FILTER_RE = re.compile(
    r"^([a-z0-9]+(?:-[a-z0-9]+)*)/([a-z0-9]+(?:-[a-z0-9]+)*)$"
)
MAX_ASSET_BYTES = 2 * 1024**3


class UpdatePublishError(RuntimeError):
    """Raised when an update release cannot be validated or published."""


class GitHubHTTPError(UpdatePublishError):
    """GitHub API non-success response with HTTP status and parsed message."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(f"GitHub API request failed ({status}): {message}")
        self.status = status


@dataclass
class PublishPlan:
    root: Path
    dist_dir: Path
    repo: str
    tag: str
    version: str
    title: str
    body: str
    prerelease: bool
    make_latest: bool
    draft: bool
    overwrite: bool
    target_commitish: str | None
    channel: str
    assets: list[Path]
    manifests: list[Path]
    api_url: str
    upload_url: str

    def summary(self) -> dict[str, Any]:
        return {
            "repo": self.repo,
            "tag": self.tag,
            "version": self.version,
            "channel": self.channel,
            "title": self.title,
            "prerelease": self.prerelease,
            "make_latest": self.make_latest,
            "keep_draft": self.draft,
            "overwrite": self.overwrite,
            "dist_dir": str(self.dist_dir),
            "upload_url": self.upload_url,
            "api_url": self.api_url,
            "assets": [
                {"name": p.name, "size": p.stat().st_size}
                for p in self.assets
            ],
            "manifests": [p.name for p in self.manifests],
        }


def _validate_repo(repo: str) -> str:
    value = (repo or "").strip()
    if value.endswith(".git"):
        value = value[:-4]
    if not REPO_RE.match(value) or value.split("/")[1] in {".", ".."}:
        raise UpdatePublishError(
            f"invalid GitHub repository {repo!r}; expected OWNER/REPO"
        )
    return value


def _repo_from_github_url(text: str) -> str | None:
    try:
        parsed = urllib.parse.urlparse(text)
    except ValueError:
        return None
    if (parsed.hostname or "").lower() != "github.com":
        return None
    parts = [p for p in parsed.path.split("/") if p]
    if len(parts) < 2 or parts[1] in {".", ".."}:
        return None
    candidate = f"{parts[0]}/{parts[1]}"
    try:
        return _validate_repo(candidate)
    except UpdatePublishError:
        return None


def _repo_from_remote_url(remote: str) -> str | None:
    text = (remote or "").strip()
    if text.endswith(".git"):
        text = text[:-4]
    for prefix in ("git@github.com:", "ssh://git@github.com/", "https://github.com/", "http://github.com/"):
        if text.startswith(prefix):
            tail = text[len(prefix) :].strip("/")
            parts = tail.split("/")
            if len(parts) >= 2:
                try:
                    return _validate_repo(f"{parts[0]}/{parts[1]}")
                except UpdatePublishError:
                    return None
    return _repo_from_github_url(text)


def _git_origin_remote(root: Path) -> str | None:
    if shutil.which("git") is None:
        return None
    try:
        proc = subprocess.run(
            ["git", "-C", str(root), "remote", "get-url", "origin"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout.strip() or None


def resolve_github_token(
    explicit: str | None = None,
    env: Mapping[str, str] | None = None,
) -> str | None:
    env_map = os.environ if env is None else env
    for candidate in (
        explicit,
        env_map.get("GITHUB_TOKEN"),
        env_map.get("GH_TOKEN"),
    ):
        if candidate and candidate.strip():
            return candidate.strip()
    if shutil.which("gh") is None:
        return None
    try:
        proc = subprocess.run(
            ["gh", "auth", "token"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    token = proc.stdout.strip() if proc.returncode == 0 else ""
    return token or None


def _validate_base_url(raw: str, label: str) -> str:
    text = (raw or "").strip().rstrip("/")
    parsed = urllib.parse.urlparse(text)
    if parsed.scheme not in {"https", "http"} or not parsed.netloc:
        raise UpdatePublishError(f"{label} must be an http(s) URL")
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise UpdatePublishError(f"{label} must not contain credentials, query or fragment")
    if parsed.scheme == "http" and (parsed.hostname or "").lower() not in {
        "127.0.0.1",
        "localhost",
        "::1",
    }:
        raise UpdatePublishError(f"{label} must use https")
    return text


def _default_upload_base(api_url: str) -> str:
    if api_url == "https://api.github.com":
        return "https://uploads.github.com"
    if api_url.endswith("/api/v3"):
        return api_url[: -len("/v3")] + "/uploads"
    return api_url


def _normalize_version_checked(value: str) -> str:
    try:
        return normalize_version(value)
    except UpdateManifestError as exc:
        raise UpdatePublishError(str(exc)) from exc


def _validate_asset_name(name: str) -> None:
    if not ASSET_NAME_RE.match(name):
        raise UpdatePublishError(
            f"unsafe or unsupported release asset filename {name!r}; "
            "use letters, digits, '.', '_', '+', '-' without spaces or path separators"
        )


def build_publish_plan(
    root: Path,
    *,
    dist_dir: Path | None = None,
    repo: str | None = None,
    tag: str | None = None,
    version: str | None = None,
    title: str | None = None,
    body: str | None = None,
    extra_files: Sequence[Path] = (),
    platform_filters: Sequence[str] = (),
    draft: bool = False,
    overwrite: bool = False,
    prerelease: bool | None = None,
    make_latest: bool | None = None,
    target_commitish: str | None = None,
    env: Mapping[str, str] | None = None,
    git_remote: str | None = None,
    api_url: str | None = None,
    upload_url: str | None = None,
) -> PublishPlan:
    env_map = os.environ if env is None else env
    project_root = Path(root).resolve()
    try:
        project = load_project(project_root, require_entry=False)
    except (OSError, ValueError) as exc:
        raise UpdatePublishError(f"could not load project: {exc}") from exc

    options = updater_options_from_config(project.plugins)
    if options is None:
        raise UpdatePublishError(
            "the updater plugin is not enabled; add [plugins.updater] to pywing.toml first"
        )
    try:
        plugin = updater(**options)
    except ValueError as exc:
        raise UpdatePublishError(f"invalid [plugins.updater] config: {exc}") from exc

    raw_version = version or plugin.resolve_version(project_root)
    if not raw_version:
        raise UpdatePublishError(
            "could not resolve app version; set [plugins.updater].version, "
            "pyproject.toml [project].version, or pass --version"
        )
    resolved_version = _normalize_version_checked(str(raw_version))

    tag_value = (tag or f"v{resolved_version}").strip()
    if (
        not TAG_RE.match(tag_value)
        or ".." in tag_value
        or tag_value.endswith(".")
    ):
        raise UpdatePublishError(f"invalid release tag {tag_value!r}")
    tag_version_part = tag_value[1:] if tag_value.startswith("v") else tag_value
    if _normalize_version_checked(tag_version_part) != resolved_version:
        raise UpdatePublishError(
            f"tag {tag_value!r} does not match version {resolved_version!r} "
            f"(expected tag v{resolved_version})"
        )

    resolved_repo: str | None = None
    lazy_candidates: list[Callable[[], str | None]] = [
        lambda: repo,
        lambda: _repo_from_github_url(plugin.url),
        lambda: env_map.get("GITHUB_REPOSITORY"),
        lambda: _repo_from_remote_url(
            git_remote if git_remote is not None else (_git_origin_remote(project_root) or "")
        ),
    ]
    for get_candidate in lazy_candidates:
        candidate_repo = get_candidate()
        if candidate_repo and str(candidate_repo).strip():
            resolved_repo = _validate_repo(str(candidate_repo))
            break
    if resolved_repo is None:
        raise UpdatePublishError(
            "could not determine GitHub repository; pass --repo OWNER/REPO, "
            "set GITHUB_REPOSITORY, use a github.com updater url, or set git origin"
        )

    raw_dist = Path(dist_dir) if dist_dir is not None else project.output_dir
    dist_path = (raw_dist if raw_dist.is_absolute() else project_root / raw_dist).resolve()
    if not dist_path.is_dir():
        raise UpdatePublishError(f"dist directory does not exist: {dist_path}")

    app_id_opt = options.get("app_id")
    expected_app_id = (
        str(app_id_opt).strip()
        if isinstance(app_id_opt, str) and app_id_opt.strip()
        else default_app_id(project.name, project.bundle_id)
    )

    if platform_filters:
        feed_names: list[str] = []
        for item in platform_filters:
            match = PLATFORM_FILTER_RE.match(item.strip())
            if not match:
                raise UpdatePublishError(
                    f"invalid platform filter {item!r}; expected e.g. windows/x64"
                )
            feed_names.append(feed_filename(match.group(1), match.group(2)))
        feed_paths = []
        for name in sorted(set(feed_names)):
            candidate = dist_path / name
            if not candidate.is_file():
                raise UpdatePublishError(f"expected feed manifest is missing: {candidate}")
            feed_paths.append(candidate)
    else:
        feed_paths = sorted(
            p for p in dist_path.glob("update-*.json") if p.is_file()
        )
        if not feed_paths:
            raise UpdatePublishError(
                f"no update-*.json manifests found in {dist_path}; "
                "build the installer first with PYWING_UPDATE_PRIVATE_KEY set"
            )

    asset_map: dict[str, Path] = {}
    feed_name_set = {p.name for p in feed_paths}
    first_notes = ""
    for feed_path in feed_paths:
        try:
            data = json.loads(feed_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise UpdatePublishError(
                f"could not read manifest {feed_path}: {exc}"
            ) from exc
        try:
            verified = verify_manifest(
                data,
                plugin.public_key,
                expected_app_id=expected_app_id,
                expected_channel=plugin.channel,
            )
        except (UpdateManifestError, ValueError) as exc:
            raise UpdatePublishError(
                f"manifest {feed_path.name} failed verification: {exc}"
            ) from exc

        expected_name = feed_filename(verified["platform"], verified["arch"])
        if feed_path.name != expected_name:
            raise UpdatePublishError(
                f"manifest file {feed_path.name!r} does not match signed platform/arch "
                f"(expected {expected_name!r})"
            )
        if _normalize_version_checked(str(verified["version"])) != resolved_version:
            raise UpdatePublishError(
                f"manifest {feed_path.name} version {verified['version']!r} does not "
                f"match release version {resolved_version!r}"
            )

        asset_name = verified["url"]
        if (
            not isinstance(asset_name, str)
            or asset_name != Path(asset_name).name
            or "/" in asset_name
            or "\\" in asset_name
            or asset_name in {".", ".."}
        ):
            raise UpdatePublishError(
                f"manifest {feed_path.name} url must be a plain filename: {asset_name!r}"
            )
        _validate_asset_name(asset_name)
        if asset_name in feed_name_set:
            raise UpdatePublishError(
                f"installer asset {asset_name!r} collides with a feed manifest name"
            )
        asset_path = dist_path / asset_name
        if not asset_path.is_file():
            raise UpdatePublishError(
                f"manifest {feed_path.name} references missing installer: {asset_path}"
            )
        digest, size = sha256_file(asset_path)
        if digest != verified["sha256"] or size != verified["size"]:
            raise UpdatePublishError(
                f"installer {asset_path} sha256/size does not match manifest "
                f"{feed_path.name}; rebuild or re-sign before publishing"
            )
        existing = asset_map.get(asset_name)
        if existing is not None and existing.resolve() != asset_path.resolve():
            raise UpdatePublishError(f"duplicate asset name {asset_name!r}")
        asset_map[asset_name] = asset_path
        if not first_notes and verified.get("notes"):
            first_notes = str(verified["notes"])

    for extra in extra_files:
        extra_path = Path(extra).resolve()
        if not extra_path.is_file():
            raise UpdatePublishError(f"--files asset does not exist: {extra_path}")
        name = extra_path.name
        if name.startswith("update-") and name.endswith(".json"):
            raise UpdatePublishError(
                f"feed manifest {name!r} must come from dist-dir so it is signature-checked, "
                "not --files"
            )
        _validate_asset_name(name)
        existing = asset_map.get(name)
        if existing is not None and existing.resolve() != extra_path:
            raise UpdatePublishError(f"duplicate asset name {name!r}")
        asset_map[name] = extra_path

    assets = [asset_map[name] for name in sorted(asset_map)]
    for path in assets:
        if path.stat().st_size >= MAX_ASSET_BYTES:
            raise UpdatePublishError(
                f"asset {path.name} exceeds GitHub's 2 GiB release asset limit"
            )

    is_prerelease = (
        bool(prerelease)
        if prerelease is not None
        else Version(resolved_version).is_prerelease
    )
    latest_flag = (not is_prerelease) if make_latest is None else bool(make_latest)
    if is_prerelease and latest_flag:
        raise UpdatePublishError(
            "prerelease releases cannot be marked latest; omit --latest"
        )

    release_body = (
        body
        if body is not None
        else (extract_changelog_notes(project_root, resolved_version) or first_notes)
    )
    normalized_api = _validate_base_url(
        api_url or env_map.get("GITHUB_API_URL") or "https://api.github.com",
        "api_url",
    )
    normalized_upload = _validate_base_url(
        upload_url or _default_upload_base(normalized_api),
        "upload_url",
    )

    return PublishPlan(
        root=project_root,
        dist_dir=dist_path,
        repo=resolved_repo,
        tag=tag_value,
        version=resolved_version,
        title=(title or tag_value).strip() or tag_value,
        body=release_body,
        prerelease=is_prerelease,
        make_latest=latest_flag,
        draft=bool(draft),
        overwrite=bool(overwrite),
        target_commitish=(target_commitish.strip() if target_commitish and target_commitish.strip() else None),
        channel=plugin.channel,
        assets=assets,
        manifests=[p.resolve() for p in feed_paths],
        api_url=normalized_api,
        upload_url=normalized_upload,
    )


class GitHubReleaseClient:
    """Minimal GitHub Releases REST client using stdlib urllib."""

    def __init__(
        self,
        token: str,
        repo: str,
        *,
        api_url: str = "https://api.github.com",
        upload_url: str | None = None,
        timeout: float = 120.0,
        opener: Callable[..., Any] | None = None,
    ) -> None:
        self._token = token
        self.repo = _validate_repo(repo)
        self.api_url = api_url.rstrip("/")
        self.upload_url = (upload_url or _default_upload_base(self.api_url)).rstrip("/")
        self.timeout = timeout
        self._opener = opener or urllib.request.urlopen

    def _request(
        self,
        method: str,
        url: str,
        *,
        payload: Mapping[str, Any] | None = None,
        raw: bytes | None = None,
        content_type: str | None = None,
        expected: tuple[int, ...] = (200, 201),
    ) -> tuple[int, Any]:
        headers = {
            "Authorization": f"Bearer {self._token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "pywing-update-publish",
        }
        body: bytes | None = None
        if payload is not None:
            body = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        elif raw is not None:
            body = raw
            headers["Content-Type"] = content_type or "application/octet-stream"

        request = urllib.request.Request(url, data=body, headers=headers, method=method)
        try:
            with self._opener(request, timeout=self.timeout) as response:
                status = int(
                    getattr(response, "status", 0) or response.getcode()
                )
                content = response.read()
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            message = detail.strip() or str(exc)
            try:
                parsed_err = json.loads(detail)
            except json.JSONDecodeError:
                parsed_err = None
            if isinstance(parsed_err, dict):
                message = str(parsed_err.get("message") or message)
                errors = parsed_err.get("errors")
                if errors:
                    message = f"{message} ({json.dumps(errors, ensure_ascii=False)[:300]})"
            raise GitHubHTTPError(int(exc.code), message) from exc
        except urllib.error.URLError as exc:
            raise UpdatePublishError(f"GitHub API network error: {exc.reason}") from exc

        if status not in expected:
            raise GitHubHTTPError(status, content.decode("utf-8", errors="replace")[:300])
        if not content:
            return status, {}
        try:
            parsed = json.loads(content.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise UpdatePublishError("GitHub API returned invalid JSON") from exc
        return status, parsed

    def _request_dict(
        self, method: str, url: str, *, payload: Mapping[str, Any] | None = None
    ) -> dict[str, Any]:
        _, data = self._request(method, url, payload=payload)
        if not isinstance(data, dict):
            raise UpdatePublishError("GitHub API returned a non-object JSON payload")
        return data

    def get_release_by_tag(self, tag: str) -> dict[str, Any] | None:
        quoted = urllib.parse.quote(tag, safe="")
        try:
            return self._request_dict(
                "GET", f"{self.api_url}/repos/{self.repo}/releases/tags/{quoted}"
            )
        except GitHubHTTPError as exc:
            if exc.status == 404:
                return None
            raise

    def create_release(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        return self._request_dict(
            "POST", f"{self.api_url}/repos/{self.repo}/releases", payload=payload
        )

    def update_release(self, release_id: int, payload: Mapping[str, Any]) -> dict[str, Any]:
        return self._request_dict(
            "PATCH",
            f"{self.api_url}/repos/{self.repo}/releases/{int(release_id)}",
            payload=payload,
        )

    def list_assets(self, release_id: int) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        page = 1
        while True:
            query = urllib.parse.urlencode({"per_page": 100, "page": page})
            url = f"{self.api_url}/repos/{self.repo}/releases/{int(release_id)}/assets?{query}"
            _, batch = self._request("GET", url)
            if not isinstance(batch, list):
                raise UpdatePublishError("GitHub assets response is not a list")
            result.extend(item for item in batch if isinstance(item, dict))
            if len(batch) < 100:
                return result
            page += 1

    def delete_asset(self, asset_id: int) -> None:
        self._request(
            "DELETE",
            f"{self.api_url}/repos/{self.repo}/releases/assets/{int(asset_id)}",
            expected=(204,),
        )

    def upload_asset(
        self, release_id: int, file_path: Path, name: str
    ) -> dict[str, Any]:
        query = urllib.parse.urlencode({"name": name})
        url = (
            f"{self.upload_url}/repos/{self.repo}/releases/{int(release_id)}"
            f"/assets?{query}"
        )
        raw = Path(file_path).read_bytes()
        _, data = self._request(
            "POST",
            url,
            raw=raw,
            content_type="application/octet-stream",
            expected=(201,),
        )
        if data.get("state") != "uploaded" or data.get("size") != len(raw):
            raise UpdatePublishError(
                f"GitHub did not confirm asset {name!r} as fully uploaded "
                f"(state={data.get('state')!r}, size={data.get('size')!r})"
            )
        return data


def execute_publish_plan(
    plan: PublishPlan,
    *,
    token: str | None = None,
    client: GitHubReleaseClient | None = None,
    log: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    say = log or (lambda _msg: None)
    gh = client
    if gh is None:
        resolved_token = resolve_github_token(token)
        if not resolved_token:
            raise UpdatePublishError(
                "no GitHub token found; set GITHUB_TOKEN or GH_TOKEN, pass --token, "
                "or run `gh auth login`"
            )
        gh = GitHubReleaseClient(
            resolved_token,
            plan.repo,
            api_url=plan.api_url,
            upload_url=plan.upload_url,
        )

    existing = gh.get_release_by_tag(plan.tag)
    release_id: int
    release_url = ""
    if existing is not None:
        if not existing.get("draft"):
            raise UpdatePublishError(
                f"release {plan.tag} on {plan.repo} is already published; refusing to "
                "modify published release assets (publish a new version instead)"
            )
        if not plan.overwrite:
            raise UpdatePublishError(
                f"a draft release for tag {plan.tag} already exists on {plan.repo}; "
                "re-run with --overwrite to reuse and complete that draft"
            )
        release_id = int(existing["id"])
        release_url = str(existing.get("html_url") or "")
        patch: dict[str, Any] = {
            "name": plan.title,
            "body": plan.body,
            "prerelease": plan.prerelease,
        }
        if plan.target_commitish:
            patch["target_commitish"] = plan.target_commitish
        gh.update_release(release_id, patch)
        say(f"Reusing draft release {plan.tag} (id {release_id})")
    else:
        payload: dict[str, Any] = {
            "tag_name": plan.tag,
            "name": plan.title,
            "body": plan.body,
            "draft": True,
            "prerelease": plan.prerelease,
            "make_latest": "false",
        }
        if plan.target_commitish:
            payload["target_commitish"] = plan.target_commitish
        created = gh.create_release(payload)
        release_id = int(created["id"])
        release_url = str(created.get("html_url") or "")
        say(f"Created draft release {plan.tag} (id {release_id})")

    try:
        existing_by_name = {
            item.get("name"): item for item in gh.list_assets(release_id)
        }
        for asset_path in plan.assets + plan.manifests:
            name = asset_path.name
            prior = existing_by_name.get(name)
            if prior is not None and prior.get("id") is not None:
                gh.delete_asset(int(prior["id"]))
                say(f"Deleted stale draft asset {name}")
            uploaded = gh.upload_asset(release_id, asset_path, name)
            say(
                f"Uploaded {name} ({uploaded.get('size')} bytes)"
            )
    except Exception as exc:
        raise UpdatePublishError(
            f"{exc}; draft release left unpublished"
            + (f" at {release_url}" if release_url else "")
            + " — fix the cause and re-run with --overwrite to resume, or delete the draft"
        ) from exc

    if plan.draft:
        say(f"Draft release ready (kept unpublished): {release_url}")
        return {
            "repo": plan.repo,
            "tag": plan.tag,
            "release_id": release_id,
            "url": release_url,
            "draft": True,
            "assets": [p.name for p in plan.assets],
            "manifests": [p.name for p in plan.manifests],
        }

    published = gh.update_release(
        release_id,
        {
            "draft": False,
            "prerelease": plan.prerelease,
            "make_latest": "true" if plan.make_latest else "false",
        },
    )
    final_url = str(published.get("html_url") or release_url)
    say(f"Published release {plan.tag}: {final_url}")
    return {
        "repo": plan.repo,
        "tag": plan.tag,
        "release_id": release_id,
        "url": final_url,
        "draft": bool(published.get("draft", False)),
        "assets": [p.name for p in plan.assets],
        "manifests": [p.name for p in plan.manifests],
    }
