import argparse
import base64
import hashlib
import json
import os
import re
import subprocess
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


def get(url, authorization, accept=None):
    request = urllib.request.Request(url)
    request.add_unredirected_header("Authorization", authorization)
    if accept:
        request.add_header("Accept", accept)
    return urllib.request.urlopen(request, timeout=120)


def release(tool, filename, authorization):
    base = f"https://api.github.com/repos/ponylang/{tool}/releases"
    url = base + "/latest"
    while url:
        if url == base + "/latest":
            try:
                with get(url, authorization) as response:
                    releases = [json.load(response)]
            except urllib.error.HTTPError as err:
                if err.code != 404:
                    raise
                releases = []
            url = base + "?per_page=20"
        else:
            with get(url, authorization) as response:
                releases = json.load(response)
                link = re.search(r'<([^>]+)>; rel="next"', response.headers.get("Link", ""))
                url = link[1] if link else None
                if url and not url.startswith("https://api.github.com/"):
                    raise ValueError(f"Unexpected release pagination URL for {tool}")
        for item in releases:
            if item["prerelease"] or item["draft"]:
                continue
            assets = {a["name"]: a for a in item["assets"] if a["state"] == "uploaded"}
            if filename in assets and filename + ".sha512" in assets:
                asset_url = f"{base}/assets/{assets[filename]['id']}"
                checksum_url = f"{base}/assets/{assets[filename + '.sha512']['id']}"
                accept = "application/octet-stream"
                with get(checksum_url, authorization, accept) as checksum:
                    digest = checksum.read(256).decode("ascii").strip()
                if not re.fullmatch(r"[0-9a-f]{128}", digest):
                    raise ValueError(f"Invalid SHA-512 checksum for {filename}")
                return asset_url, "sha512", digest, authorization, accept
    raise ValueError(f"No release contains both {filename} and {filename}.sha512")


def nightly(tool, triple, filename, token):
    repo = f"ponylang/nightly/{tool}-{triple}"
    base = f"https://ghcr.io/v2/{repo}"
    query = urllib.parse.urlencode({"service": "ghcr.io", "scope": f"repository:{repo}:pull"})
    credentials = f"{os.environ['GITHUB_ACTOR']}:{token}"
    basic = base64.b64encode(credentials.encode()).decode("ascii")
    with get(f"https://ghcr.io/token?{query}", f"Basic {basic}") as response:
        authorization = f"Bearer {json.load(response)['token']}"

    url = f"{base}/tags/list?n=100"
    newest = ""
    while url:
        with get(url, authorization) as response:
            for tag in json.load(response)["tags"]:
                if re.fullmatch(r"[0-9]{8}", tag) and tag > newest:
                    newest = tag
            link = re.search(r'<([^>]+)>; rel="next"', response.headers.get("Link", ""))
        url = urllib.parse.urljoin(url, link[1]) if link else None
        if url and not url.startswith(f"{base}/tags/list?"):
            raise ValueError(f"Unexpected pagination URL for {repo}")
    if not newest:
        raise ValueError(f"No nightly tags for {repo}")
    accept = "application/vnd.oci.image.manifest.v1+json"
    with get(f"{base}/manifests/{newest}", authorization, accept) as response:
        manifest = json.load(response)
    layer, = manifest["layers"]
    if (manifest["artifactType"] != "application/vnd.ponylang.nightly.v1"
            or layer["annotations"]["org.opencontainers.image.title"] != filename):
        raise ValueError(f"Unexpected archive in manifest for {filename}")
    digest = layer["digest"]
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
        raise ValueError(f"Invalid archive digest for {filename}")
    return f"{base}/blobs/{digest}", "sha256", digest[7:], authorization, None


def install(tool, channel, triple, dest):
    windows = triple.endswith("-pc-windows-msvc")
    token = os.environ["GITHUB_TOKEN"]
    extension = ".zip" if windows else ".tar.gz"
    filename = f"{tool}-{triple}{extension}"
    if channel == "release":
        url, algorithm, digest, authorization, accept = release(tool, filename, f"Bearer {token}")
    else:
        url, algorithm, digest, authorization, accept = nightly(tool, triple, filename, token)
    print(f"Installing {filename} ({channel}) in {dest}", flush=True)
    with tempfile.TemporaryDirectory() as temp:
        archive = Path(temp) / filename
        hasher = hashlib.new(algorithm)
        with get(url, authorization, accept) as response, archive.open("wb") as target:
            while chunk := response.read(1024 * 1024):
                target.write(chunk)
                hasher.update(chunk)
        if hasher.hexdigest() != digest:
            raise ValueError(f"Checksum mismatch for {filename}")
        dest.mkdir(parents=True, exist_ok=True)
        extract = ["tar", "-xf", str(archive), "-C", str(dest)]
        if not windows:
            extract.append("--strip-components=1")
        subprocess.run(extract, check=True)


def main():
    args = argparse.ArgumentParser()
    args.add_argument("tool", choices=["ponyc", "corral"])
    args.add_argument("channel", choices=["release", "nightly"])
    args.add_argument("triple", choices=[
        "arm64-apple-darwin",
        "arm64-pc-windows-msvc",
        "x86-64-apple-darwin",
        "x86-64-pc-windows-msvc",
    ])
    args.add_argument("destination", type=Path)
    options = args.parse_args()
    install(options.tool, options.channel, options.triple, options.destination)


if __name__ == "__main__":
    main()
