"""Publish the verified artifact from the current source tag."""

import hashlib
import io
import json
import os
import re
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zipfile import BadZipFile, ZipFile


SOURCE = "whoisyouridol/auto-upload"
DESTINATION = "whoisyouridol/auto-upload-extension-releases"
API = "https://api.github.com/repos"
RELEASES = f"{API}/{DESTINATION}/releases"
RELEASE_URL = f"https://github.com/{DESTINATION}/releases"
PRODUCT = "automatic-upload-ss-myhome"
ASSETS = {
    "auto-upload-extension.zip": "application/zip",
    "auto-upload-setup.zip": "application/zip",
    "extension-update.json": "application/json",
}
MAX_PACKAGE = 32 * 1024 * 1024
MAX_ARTIFACT = 2 * MAX_PACKAGE + 128 * 1024
MAX_METADATA = 64 * 1024


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


OPENER = build_opener(NoRedirect())


def open_request(method, url, token="", body=None, content_type="application/json"):
    request = Request(url, data=body, method=method, headers={
        "Accept": "application/vnd.github+json",
        "Content-Type": content_type,
        "User-Agent": "AutoUploadReleaseWorkflow/1.0",
        "X-GitHub-Api-Version": "2022-11-28",
    })
    if token:
        request.add_unredirected_header("Authorization", f"Bearer {token}")
    return OPENER.open(request, timeout=25)


def github_json(method, url, token="", body=None, content_type="application/json", missing=False):
    if isinstance(body, dict):
        body = json.dumps(body).encode("utf-8")
    try:
        with open_request(method, url, token, body, content_type) as response:
            return json.load(response)
    except HTTPError as error:
        error.close()
        if missing and error.code == 404:
            return None
        raise ValueError(f"GitHub {method} {urlsplit(url).path} returned HTTP {error.code}.") from None


def version_key(version):
    if not re.fullmatch(r"(0|[1-9][0-9]{0,4})(\.(0|[1-9][0-9]{0,4})){0,3}", version):
        raise ValueError("Enter a Chrome version such as 0.7.16.")
    parts = tuple(map(int, version.split(".")))
    if not any(parts) or max(parts) > 65535:
        raise ValueError("Chrome version components must be between 0 and 65535.")
    return parts + (0,) * (4 - len(parts))


def tag_commit(tag, token):
    source = f"{API}/{SOURCE}/git"
    reference = github_json("GET", f"{source}/ref/tags/{quote(tag)}", token)["object"]
    if reference["type"] == "tag":
        reference = github_json("GET", f"{source}/tags/{reference['sha']}", token)["object"]
    if reference["type"] != "commit" or not re.fullmatch(r"[0-9a-f]{40}", reference["sha"]):
        raise ValueError(f"Source tag {tag} does not point to a commit.")
    return reference["sha"]


def download_artifact(artifact, token):
    url = f"{API}/{SOURCE}/actions/artifacts/{artifact['id']}/zip"
    try:
        with open_request("GET", url, token) as response:
            data = response.read(MAX_ARTIFACT + 1)
    except HTTPError as error:
        location = error.headers.get("Location", "")
        error.close()
        target = urlsplit(location)
        if error.code != 302 or target.scheme != "https" or not target.hostname or target.username is not None:
            raise ValueError(f"GitHub artifact redirect failed with HTTP {error.code}.") from None
        try:
            with open_request("GET", location) as response:
                data = response.read(MAX_ARTIFACT + 1)
        except HTTPError as download_error:
            download_error.close()
            raise ValueError(f"Artifact download returned HTTP {download_error.code}.") from None
    if len(data) > MAX_ARTIFACT or artifact.get("digest") != digest(data):
        raise ValueError("The GitHub artifact is too large or its SHA-256 does not match.")
    return data


def digest(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


def read_zip(path_data, member):
    with ZipFile(io.BytesIO(path_data)) as archive:
        info = archive.getinfo(member)
        if info.file_size > MAX_METADATA or archive.namelist().count(member) != 1:
            raise ValueError(f"Invalid metadata file in package: {member}.")
        return json.loads(archive.read(info))


def validate_artifact(data, version, tag, commit):
    with ZipFile(io.BytesIO(data)) as archive:
        names = sorted(archive.namelist())
        if names != sorted([*ASSETS, "RELEASE.txt"]):
            raise ValueError("The artifact must contain exactly the two ZIPs, update JSON and RELEASE.txt.")
        for entry in archive.infolist():
            limit = MAX_PACKAGE if entry.filename.endswith(".zip") else MAX_METADATA
            if entry.file_size > limit:
                raise ValueError(f"The artifact entry {entry.filename} exceeds the allowed size.")
        notes = archive.read("RELEASE.txt").decode("utf-8-sig").splitlines()
        expected_notes = {
            f"Source commit: {commit}",
            f"Release tag (must match exactly): {tag}",
            f"Release repository: https://github.com/{DESTINATION}",
        }
        if not expected_notes.issubset(notes):
            raise ValueError("Artifact provenance does not match the requested tag and commit.")
        assets = {name: archive.read(name) for name in ASSETS}

    package = assets["auto-upload-extension.zip"]
    descriptor = json.loads(assets["extension-update.json"])
    expected = {
        "schemaVersion": 1,
        "extensionName": PRODUCT,
        "version": version,
        "packageUrl": f"{RELEASE_URL}/download/{tag}/auto-upload-extension.zip",
        "size": len(package),
        "sha256": digest(package).removeprefix("sha256:"),
    }
    if descriptor != expected:
        raise ValueError("The update descriptor does not match the version, URL or package SHA-256.")
    manifest = read_zip(package, "manifest.json")
    if (manifest.get("name"), manifest.get("version"), manifest.get("manifest_version")) != (PRODUCT, version, 3):
        raise ValueError("The Chrome manifest does not match the update descriptor.")
    settings = read_zip(assets["auto-upload-setup.zip"], "update-settings.json")
    if settings.get("feedUrl") != f"{RELEASE_URL}/latest/download/extension-update.json":
        raise ValueError("The installer points to a different update channel.")
    return assets


def get_build(version, tag, token):
    commit = tag_commit(tag, token)
    query = urlencode({"event": "push", "head_sha": commit, "status": "success", "per_page": 50})
    workflow = f"{API}/{SOURCE}/actions/workflows/extension-release.yml"
    runs = github_json("GET", f"{workflow}/runs?{query}", token)["workflow_runs"]
    match = next((run for run in runs if
                  run["head_branch"] == tag and run["head_sha"] == commit
                  and run["conclusion"] == "success" and run["event"] == "push"
                  and run["head_repository"]["full_name"] == SOURCE), None)
    if not match:
        raise ValueError(f"No successful build for the current {tag} ({commit[:7]}).")
    url = f"{API}/{SOURCE}/actions/runs/{match['id']}/artifacts"
    items = github_json("GET", url, token)["artifacts"]
    artifacts = [item for item in items if item["name"] == f"extension-release-{version}" and not item["expired"]]
    if len(artifacts) != 1:
        raise ValueError("Expected exactly one unexpired artifact from the successful build.")
    assets = validate_artifact(download_artifact(artifacts[0], token), version, tag, commit)
    print(f"Verified {tag} at {commit} from {match['html_url']}", flush=True)
    return assets, commit, match["html_url"]


def current_latest(version, token):
    latest = github_json("GET", f"{RELEASES}/latest", token, missing=True)
    if latest and version_key(latest["tag_name"].removeprefix("extension-v")) > version_key(version):
        raise ValueError(f"{latest['tag_name']} is already Latest. Publish a higher version.")
    return latest


def check_asset(asset, data):
    if asset["state"] != "uploaded" or asset["size"] != len(data) or asset.get("digest") != digest(data):
        raise ValueError(f"Existing or uploaded asset differs from the verified build: {asset['name']}.")


def publish(version, tag, assets, commit, build_url, source_token, release_token):
    latest = current_latest(version, release_token)
    release = github_json("GET", f"{RELEASES}/tags/{quote(tag)}", release_token, missing=True)
    if not release:
        releases = github_json("GET", f"{RELEASES}?per_page=100", release_token)
        release = next((item for item in releases if item["tag_name"] == tag), None)
    if not release:
        release = github_json("POST", RELEASES, release_token, {
            "tag_name": tag, "target_commitish": "main", "name": f"Auto Upload {version}",
            "draft": True, "prerelease": False,
            "body": (
                "Установочный комплект Auto Upload для Windows. "
                "Скачайте auto-upload-setup.zip и запустите Install.cmd. "
                "Для обновления используйте ярлык «Обновить Auto Upload».\n\n"
                f"Исходный коммит: `{commit}`"
            ),
        })
    release_id = release["id"]
    existing = {asset["name"]: asset for asset in release["assets"]}
    if set(existing) - set(assets):
        raise ValueError("The existing release has unexpected assets. Inspect it before continuing.")
    if not release["draft"]:
        if set(existing) != set(assets) or not latest or latest["id"] != release_id:
            raise ValueError("The published release has different assets or is not the Latest release.")
        for name, data in assets.items():
            check_asset(existing[name], data)
        print(f"Already published as Latest: {release['html_url']}")
        return

    upload = f"https://uploads.github.com/repos/{DESTINATION}/releases/{release_id}/assets"
    for name, data in assets.items():
        asset = existing.get(name)
        if asset is None:
            asset = github_json("POST", f"{upload}?{urlencode({'name': name})}", release_token, data, ASSETS[name])
            if asset["name"] != name:
                raise ValueError("GitHub did not return the asset that was uploaded.")
        check_asset(asset, data)
        print(f"Verified asset {name}", flush=True)

    # Stop if the tag was moved or a newer release was published while assets uploaded.
    if tag_commit(tag, source_token) != commit:
        raise ValueError("The source tag moved during publication. The release remains a draft.")
    current_latest(version, release_token)
    release = github_json("PATCH", f"{RELEASES}/{release_id}", release_token, {
        "draft": False, "prerelease": False, "make_latest": "true",
    })
    latest = current_latest(version, release_token)
    if release["draft"] or not latest or latest["id"] != release_id:
        raise ValueError("GitHub did not confirm this release as Latest.")
    print(f"Published {tag} as Latest: {release['html_url']}")
    print(f"Build: {build_url}")


def main():
    version = os.environ.get("RELEASE_VERSION", "")
    version_key(version)
    tag = f"extension-v{version}"
    source_token = os.environ.get("SOURCE_ACTIONS_TOKEN", "")
    dry_run = os.environ.get("DRY_RUN", "true") == "true"
    release_token = os.environ.get("RELEASE_TOKEN", "")
    if not source_token:
        raise ValueError("Add SOURCE_ACTIONS_TOKEN to the release repository's Actions secrets.")
    if not dry_run and not release_token:
        raise ValueError("A release token with contents: write is required to publish.")
    assets, commit, build_url = get_build(version, tag, source_token)
    if dry_run:
        current_latest(version, "")
        print("Dry run passed. No release was created or changed.")
    else:
        publish(version, tag, assets, commit, build_url, source_token, release_token)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, URLError, OSError, BadZipFile, KeyError, TypeError) as error:
        message = str(error) if isinstance(error, ValueError) else type(error).__name__
        print(f"Release workflow stopped: {message}", file=sys.stderr)
        sys.exit(1)
