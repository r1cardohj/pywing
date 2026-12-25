from __future__ import annotations

import io
import json
import urllib.error
import urllib.parse
from pathlib import Path
from typing import Any

import pytest
from click.testing import CliRunner

from pywing.cli import main
from pywing.update_manifest import (
    MANIFEST_SCHEMA_VERSION,
    generate_keypair,
    sha256_file,
    sign_manifest,
)
from pywing.update_publish import (
    GitHubHTTPError,
    GitHubReleaseClient,
    UpdatePublishError,
    build_publish_plan,
    execute_publish_plan,
    resolve_github_token,
)


@pytest.fixture(scope="module")
def keypair() -> tuple[str, str]:
    return generate_keypair()


def _write_signed_feed(
    dist: Path,
    keypair: tuple[str, str],
    *,
    installer_name: str = "demo-setup.exe",
    platform: str = "windows",
    arch: str = "x64",
    version: str = "1.2.3",
    channel: str = "stable",
    app_id: str = "com.example.demo",
    installer_bytes: bytes = b"fake-installer-bytes",
    url_override: str | None = None,
) -> tuple[Path, Path]:
    dist.mkdir(parents=True, exist_ok=True)
    installer = dist / installer_name
    installer.write_bytes(installer_bytes)
    digest, size = sha256_file(installer)
    payload = {
        "schema": MANIFEST_SCHEMA_VERSION,
        "app_id": app_id,
        "channel": channel,
        "platform": platform,
        "arch": arch,
        "version": version,
        "published_at": "2026-12-25T00:00:00Z",
        "kind": "inno-installer",
        "url": url_override if url_override is not None else installer_name,
        "size": size,
        "sha256": digest,
    }
    feed = dist / f"update-{platform}-{arch}.json"
    feed.write_text(json.dumps(sign_manifest(payload, keypair[0])), encoding="utf-8")
    return feed, installer


def _make_project(
    tmp_path: Path,
    keypair: tuple[str, str],
    *,
    version: str = "1.2.3",
    extra_toml: str = "",
    updater_toml: str | None = None,
) -> Path:
    root = tmp_path / "app"
    root.mkdir(parents=True, exist_ok=True)
    (root / "pyproject.toml").write_text(
        f'[project]\nname = "demo"\nversion = "{version}"\n', encoding="utf-8"
    )
    (root / "CHANGELOG.md").write_text(
        f"# Changelog\n\n## {version}\n\n- Fixed important things\n\n## 1.0.0\n\n- Old\n",
        encoding="utf-8",
    )
    if updater_toml is None:
        updater_toml = (
            "[plugins.updater]\n"
            f'public_key = "{keypair[1]}"\n'
            'url = "https://github.com/acme/demo/releases/latest/download/"\n'
        )
    (root / "pywing.toml").write_text(
        '[app]\nname = "demo"\nbundle_id = "com.example.demo"\n'
        + extra_toml
        + updater_toml,
        encoding="utf-8",
    )
    return root


class _FakeResponse:
    def __init__(self, status: int, body: bytes) -> None:
        self.status = status
        self._body = body

    def getcode(self) -> int:
        return self.status

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> "_FakeResponse":
        return self

    def __exit__(self, *_args: Any) -> None:
        return None


class FakeGitHub:
    """Stateful in-memory GitHub Releases API behind a urllib-compatible opener."""

    def __init__(self) -> None:
        self.releases: dict[int, dict[str, Any]] = {}
        self.assets: dict[int, dict[str, dict[str, Any]]] = {}
        self.blobs: dict[int, bytes] = {}
        self.calls: list[tuple[str, str]] = []
        self.fail_upload_name: str | None = None
        self.bad_state_asset_name: str | None = None
        self._next_id = 100

    def _id(self) -> int:
        self._next_id += 1
        return self._next_id

    @staticmethod
    def _http_error(url: str, status: int, message: str) -> urllib.error.HTTPError:
        payload = json.dumps({"message": message}).encode("utf-8")
        return urllib.error.HTTPError(url, status, message, {}, io.BytesIO(payload))

    def __call__(self, req: Any, timeout: float | None = None) -> _FakeResponse:
        del timeout
        assert req.get_header("Authorization") == "Bearer test-token"
        parsed = urllib.parse.urlparse(req.full_url)
        path = parsed.path
        method = req.get_method()
        self.calls.append((method, path + (f"?{parsed.query}" if parsed.query else "")))
        body = req.data or b""

        if path == "/repos/acme/demo/releases":
            assert method == "POST"
            payload = json.loads(body.decode("utf-8"))
            rid = self._id()
            rec = {
                "id": rid,
                "tag_name": payload["tag_name"],
                "name": payload.get("name", ""),
                "body": payload.get("body", ""),
                "draft": payload.get("draft", False),
                "prerelease": payload.get("prerelease", False),
                "html_url": f"https://github.com/acme/demo/releases/tag/{payload['tag_name']}",
            }
            self.releases[rid] = rec
            self.assets[rid] = {}
            return _FakeResponse(201, json.dumps(rec).encode("utf-8"))

        if path.startswith("/repos/acme/demo/releases/tags/"):
            tag = urllib.parse.unquote(path.rsplit("/", 1)[1])
            for rec in self.releases.values():
                if rec["tag_name"] == tag:
                    return _FakeResponse(200, json.dumps(rec).encode("utf-8"))
            raise self._http_error(req.full_url, 404, "Not Found")

        if path.startswith("/repos/acme/demo/releases/assets/"):
            aid = int(path.rsplit("/", 1)[1])
            assert method == "DELETE"
            for items in self.assets.values():
                for name, item in list(items.items()):
                    if item["id"] == aid:
                        del items[name]
            return _FakeResponse(204, b"")

        if path.endswith("/assets") and path.startswith("/repos/acme/demo/releases/"):
            rid = int(path.split("/")[5])
            assert rid in self.releases
            if method == "GET":
                items = [
                    {k: v for k, v in item.items() if k != "_bytes"}
                    for item in self.assets[rid].values()
                ]
                return _FakeResponse(200, json.dumps(items).encode("utf-8"))
            assert method == "POST"
            name = urllib.parse.parse_qs(parsed.query)["name"][0]
            if self.fail_upload_name == name:
                raise self._http_error(req.full_url, 422, "Validation Failed")
            size = len(body)
            state = "starter" if self.bad_state_asset_name == name else "uploaded"
            aid = self._id()
            item = {"id": aid, "name": name, "size": size, "state": state, "_bytes": body}
            self.assets[rid][name] = item
            public_item = {k: v for k, v in item.items() if k != "_bytes"}
            return _FakeResponse(201, json.dumps(public_item).encode("utf-8"))

        if path.startswith("/repos/acme/demo/releases/") and method == "PATCH":
            rid = int(path.rsplit("/", 1)[1])
            payload = json.loads(body.decode("utf-8"))
            self.releases[rid].update(payload)
            return _FakeResponse(200, json.dumps(self.releases[rid]).encode("utf-8"))

        raise AssertionError(f"unexpected fake GitHub request: {method} {path}")


def _client(fake: FakeGitHub) -> GitHubReleaseClient:
    return GitHubReleaseClient(
        "test-token",
        "acme/demo",
        upload_url="https://uploads.github.com",
        opener=fake,
    )


def test_plan_happy_path_infers_repo_and_changelog(tmp_path: Path, keypair) -> None:
    root = _make_project(tmp_path, keypair)
    _write_signed_feed(root / "dist", keypair)
    plan = build_publish_plan(
        root,
        git_remote="",
        env={},
    )
    assert plan.repo == "acme/demo"
    assert plan.tag == "v1.2.3"
    assert plan.version == "1.2.3"
    assert [p.name for p in plan.assets] == ["demo-setup.exe"]
    assert [p.name for p in plan.manifests] == ["update-windows-x64.json"]
    assert "- Fixed important things" in plan.body
    assert "Old" not in plan.body
    assert plan.prerelease is False and plan.make_latest is True and plan.draft is False


def test_plan_repo_precedence_and_git_remote(tmp_path: Path, keypair) -> None:
    root = _make_project(tmp_path, keypair)
    _write_signed_feed(root / "dist", keypair)
    env = {"GITHUB_REPOSITORY": "env-owner/env-repo"}
    assert (
        build_publish_plan(root, env=env, git_remote="git@github.com:git/repo.git").repo
        == "env-owner/env-repo"
    )
    assert (
        build_publish_plan(
            root, repo="cli-owner/cli-repo", env=env, git_remote="git@github.com:git/repo.git"
        ).repo
        == "cli-owner/cli-repo"
    )
    assert (
        build_publish_plan(
            root,
            env={},
            git_remote="git@github.com:git-owner/git-repo.git",
        ).repo
        == "acme/demo"
    )
    _use_non_github_feed_url(root, keypair)
    assert (
        build_publish_plan(
            root,
            env={},
            git_remote="git@github.com:git-owner/git-repo.git",
        ).repo
        == "git-owner/git-repo"
    )
    with pytest.raises(UpdatePublishError, match="invalid GitHub repository"):
        build_publish_plan(root, repo="bad repo!!", env={}, git_remote="")
    with pytest.raises(UpdatePublishError, match="could not determine GitHub repository"):
        _expect_no_repo(root, keypair)


def _use_non_github_feed_url(root: Path, keypair) -> None:
    toml = (
        "[plugins.updater]\n"
        f'public_key = "{keypair[1]}"\n'
        'url = "https://updates.example.com/feed/"\n'
    )
    (root / "pywing.toml").write_text(
        '[app]\nname = "demo"\nbundle_id = "com.example.demo"\n' + toml,
        encoding="utf-8",
    )


def _expect_no_repo(root: Path, keypair) -> None:
    _use_non_github_feed_url(root, keypair)
    build_publish_plan(root, env={}, git_remote="")


def test_plan_prerelease_inference_and_latest_guard(tmp_path: Path, keypair) -> None:
    root = _make_project(tmp_path, keypair, version="1.2.3rc1")
    _write_signed_feed(root / "dist", keypair, version="1.2.3rc1")
    plan = build_publish_plan(root, env={}, git_remote="")
    assert plan.prerelease is True and plan.make_latest is False
    with pytest.raises(UpdatePublishError, match="prerelease releases cannot be marked latest"):
        build_publish_plan(root, env={}, git_remote="", make_latest=True)


def test_plan_rejects_tag_and_version_mismatch(tmp_path: Path, keypair) -> None:
    root = _make_project(tmp_path, keypair)
    _write_signed_feed(root / "dist", keypair)
    with pytest.raises(UpdatePublishError, match="does not match version"):
        build_publish_plan(root, tag="v9.9.9", env={}, git_remote="")
    _write_signed_feed(root / "dist", keypair, version="1.2.4")
    with pytest.raises(UpdatePublishError, match="does not match release version"):
        build_publish_plan(root, env={}, git_remote="")


def test_plan_rejects_bad_signature_wrong_key_or_channel(tmp_path: Path, keypair) -> None:
    root = _make_project(tmp_path, keypair)
    _write_signed_feed(root / "dist", keypair)
    other = generate_keypair()
    _write_signed_feed(root / "dist", other)
    with pytest.raises(UpdatePublishError, match="failed verification"):
        build_publish_plan(root, env={}, git_remote="")

    _write_signed_feed(root / "dist", keypair, channel="beta")
    with pytest.raises(UpdatePublishError, match="failed verification"):
        build_publish_plan(root, env={}, git_remote="")


def test_plan_rejects_tampered_installer_and_unsafe_manifest_url(tmp_path: Path, keypair) -> None:
    root = _make_project(tmp_path, keypair)
    dist = root / "dist"
    _, installer = _write_signed_feed(dist, keypair)
    installer.write_bytes(b"tampered!")
    with pytest.raises(UpdatePublishError, match="sha256/size does not match"):
        build_publish_plan(root, env={}, git_remote="")

    _write_signed_feed(dist, keypair, url_override="../outside.exe")
    with pytest.raises(UpdatePublishError):
        build_publish_plan(root, env={}, git_remote="")


def test_plan_extra_files_collision_and_feed_guard(tmp_path: Path, keypair) -> None:
    root = _make_project(tmp_path, keypair)
    _write_signed_feed(root / "dist", keypair)
    a_dir = tmp_path / "a"
    b_dir = tmp_path / "b"
    a_dir.mkdir()
    b_dir.mkdir()
    (a_dir / "notes.txt").write_text("a", encoding="utf-8")
    (b_dir / "notes.txt").write_text("b", encoding="utf-8")
    with pytest.raises(UpdatePublishError, match="duplicate asset name"):
        build_publish_plan(
            root, extra_files=[a_dir / "notes.txt", b_dir / "notes.txt"], env={}, git_remote=""
        )
    with pytest.raises(UpdatePublishError, match="signature-checked"):
        build_publish_plan(
            root,
            extra_files=[root / "dist" / "update-windows-x64.json"],
            env={},
            git_remote="",
        )
    extra = tmp_path / "checksums.txt"
    extra.write_text("abc", encoding="utf-8")
    plan = build_publish_plan(
        root, extra_files=[extra], env={}, git_remote=""
    )
    assert [p.name for p in plan.assets] == ["checksums.txt", "demo-setup.exe"]


def test_plan_missing_config_missing_dist_empty_dist_and_platform_filter(
    tmp_path: Path, keypair
) -> None:
    root = _make_project(tmp_path, keypair, updater_toml="")
    with pytest.raises(UpdatePublishError, match="updater plugin is not enabled"):
        build_publish_plan(root, env={}, git_remote="")

    root = _make_project(tmp_path / "p2", keypair)
    with pytest.raises(UpdatePublishError, match="dist directory does not exist"):
        build_publish_plan(root, env={}, git_remote="")
    (root / "dist").mkdir()
    with pytest.raises(UpdatePublishError, match="no update-\\*.json"):
        build_publish_plan(root, env={}, git_remote="")

    _write_signed_feed(root / "dist", keypair)
    _write_signed_feed(
        root / "dist",
        keypair,
        installer_name="demo-arm64-setup.exe",
        arch="arm64",
    )
    plan = build_publish_plan(
        root, platform_filters=["windows/arm64"], env={}, git_remote=""
    )
    assert [p.name for p in plan.assets] == ["demo-arm64-setup.exe"]
    assert [p.name for p in plan.manifests] == ["update-windows-arm64.json"]


def test_plan_without_entry_py_source_still_works(tmp_path: Path, keypair) -> None:
    root = _make_project(tmp_path, keypair)
    _write_signed_feed(root / "dist", keypair)
    assert not (root / "src-pywing").exists()
    plan = build_publish_plan(root, env={}, git_remote="")
    assert plan.version == "1.2.3"


def test_execute_publishes_draft_with_feed_last(tmp_path: Path, keypair) -> None:
    root = _make_project(tmp_path, keypair)
    _write_signed_feed(root / "dist", keypair)
    plan = build_publish_plan(root, env={}, git_remote="")
    fake = FakeGitHub()
    messages: list[str] = []
    result = execute_publish_plan(
        plan, client=_client(fake), log=messages.append
    )
    assert result["draft"] is False
    assert result["manifests"] == ["update-windows-x64.json"]
    methods_paths = fake.calls
    assert methods_paths[0] == ("GET", "/repos/acme/demo/releases/tags/v1.2.3")
    assert methods_paths[1] == ("POST", "/repos/acme/demo/releases")
    asset_uploads = [
        (i, urllib.parse.parse_qs(urllib.parse.urlparse(p).query)["name"][0])
        for i, (m, p) in enumerate(methods_paths)
        if m == "POST" and "/assets?" in p
    ]
    assert [name for _, name in asset_uploads] == ["demo-setup.exe", "update-windows-x64.json"]
    last_patch_index = max(i for i, (m, _) in enumerate(methods_paths) if m == "PATCH")
    assert last_patch_index > asset_uploads[-1][0]
    rec = fake.releases[result["release_id"]]
    assert rec["draft"] is False and rec["prerelease"] is False
    assert any("Published release" in line for line in messages)


def test_execute_keeps_draft_when_requested_and_resume_with_overwrite(
    tmp_path: Path, keypair
) -> None:
    root = _make_project(tmp_path, keypair)
    _write_signed_feed(root / "dist", keypair)
    plan_draft = build_publish_plan(root, draft=True, env={}, git_remote="")
    fake = FakeGitHub()
    res1 = execute_publish_plan(plan_draft, client=_client(fake))
    assert res1["draft"] is True
    assert fake.releases[res1["release_id"]]["draft"] is True

    plan_retry = build_publish_plan(root, env={}, git_remote="")
    with pytest.raises(UpdatePublishError, match="draft release for tag .* already exists"):
        execute_publish_plan(plan_retry, client=_client(fake))

    plan_overwrite = build_publish_plan(root, overwrite=True, env={}, git_remote="")
    res2 = execute_publish_plan(plan_overwrite, client=_client(fake))
    assert res2["release_id"] == res1["release_id"]
    assert res2["draft"] is False
    assert len(fake.assets[res1["release_id"]]) == 2


def test_execute_refuses_published_release_even_with_overwrite(tmp_path: Path, keypair) -> None:
    root = _make_project(tmp_path, keypair)
    _write_signed_feed(root / "dist", keypair)
    fake = FakeGitHub()
    plan_draft = build_publish_plan(root, draft=True, env={}, git_remote="")
    res1 = execute_publish_plan(plan_draft, client=_client(fake))
    rid = res1["release_id"]
    fake.releases[rid]["draft"] = False
    calls_before = len(fake.calls)

    plan_overwrite = build_publish_plan(root, overwrite=True, env={}, git_remote="")
    with pytest.raises(UpdatePublishError, match="already published"):
        execute_publish_plan(plan_overwrite, client=_client(fake))
    assert len(fake.calls) == calls_before + 1  # only the lookup GET


def test_execute_upload_failure_leaves_draft_and_reports_resume(
    tmp_path: Path, keypair
) -> None:
    root = _make_project(tmp_path, keypair)
    _write_signed_feed(root / "dist", keypair)
    plan = build_publish_plan(root, env={}, git_remote="")
    fake = FakeGitHub()
    fake.fail_upload_name = "demo-setup.exe"
    with pytest.raises(UpdatePublishError, match="draft release left unpublished.*--overwrite"):
        execute_publish_plan(plan, client=_client(fake))
    assert len(fake.releases) == 1
    rec = next(iter(fake.releases.values()))
    assert rec["draft"] is True
    assert fake.assets[rec["id"]] == {}

    fake.fail_upload_name = None
    fake.bad_state_asset_name = "demo-setup.exe"
    retry_plan = build_publish_plan(root, overwrite=True, env={}, git_remote="")
    with pytest.raises(UpdatePublishError, match="did not confirm asset.*draft release left unpublished"):
        execute_publish_plan(retry_plan, client=_client(fake))


def test_github_client_http_error_details() -> None:
    def bad_opener(req: Any, timeout: float | None = None) -> Any:
        raise urllib.error.HTTPError(
            req.full_url,
            422,
            "Unprocessable Entity",
            {},
            io.BytesIO(b'{"message":"Validation Failed","errors":[{"code":"custom"}]}'),
        )

    client = GitHubReleaseClient("t", "acme/demo", opener=bad_opener)
    with pytest.raises(GitHubHTTPError) as excinfo:
        client.create_release({"tag_name": "v1.2.3"})
    assert excinfo.value.status == 422
    assert "Validation Failed" in str(excinfo.value)
    assert "custom" in str(excinfo.value)


def test_resolve_github_token_precedence(monkeypatch) -> None:
    env = {"GITHUB_TOKEN": "gh-env", "GH_TOKEN": "gh-fallback"}
    assert resolve_github_token("explicit", env) == "explicit"
    assert resolve_github_token(None, env) == "gh-env"
    assert resolve_github_token(None, {"GH_TOKEN": "gh-fallback"}) == "gh-fallback"
    monkeypatch.setattr("pywing.update_publish.shutil.which", lambda _name: None)
    assert resolve_github_token(None, {}) is None


def test_cli_dry_run_and_error_reporting(tmp_path: Path, keypair) -> None:
    root = _make_project(tmp_path, keypair)
    _write_signed_feed(root / "dist", keypair)
    result = CliRunner().invoke(
        main,
        ["update-publish", "--path", str(root), "--dry-run"],
    )
    assert result.exit_code == 0, result.output
    json_part = result.output.split("\nDry run OK:")[0]
    data = json.loads(json_part)
    assert data["repo"] == "acme/demo"
    assert data["manifests"] == ["update-windows-x64.json"]

    bad = CliRunner().invoke(
        main,
        ["update-publish", "--path", str(root), "--tag", "v9.9.9", "--dry-run"],
    )
    assert bad.exit_code != 0
    assert "does not match version" in bad.output
