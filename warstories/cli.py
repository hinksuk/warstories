"""Data scripts: `python -m warstories.cli <command>`.

  check          validate the YAML knowledge base and print a summary
  load-seed      create the PostGIS schema and load the YAML into it
  verify-images  look up every image on Wikimedia Commons, confirm its licence,
                 and download a standard-size copy into IMAGE_DIR
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import httpx

from . import db
from .kb import load_yaml

COMMONS_API = "https://commons.wikimedia.org/w/api.php"
# Wikimedia asks automated clients to identify themselves.
USER_AGENT = "WarStoriesPrototype/0.1 (local not-for-profit history prototype)"
OK_LICENCES = ("public domain", "pd-", "cc0", "cc by", "cc-by")


def cmd_check(_: argparse.Namespace) -> int:
    kb = load_yaml()
    print(json.dumps({"places": len(kb.places), "counties": len(kb.counties),
                      "areas": sorted(kb.areas), "chapters": len(kb.chapters),
                      "paths": len(kb.paths), "raids": len(kb.raids),
                      "workplaces": len(kb.workplaces), "images": len(kb.images),
                      "sources": len(kb.sources), "errors": kb.errors}, indent=2))
    return 1 if kb.errors else 0


def cmd_load_seed(_: argparse.Namespace) -> int:
    kb = load_yaml()
    if kb.errors:
        print("Knowledge base has errors, not loading:\n  " + "\n  ".join(kb.errors))
        return 1
    with db.connect() as conn:
        db.create_schema(conn)
        counts = db.load_kb(conn, kb)
    print("Loaded into PostGIS:", json.dumps(counts))
    return 0


def cmd_verify_images(args: argparse.Namespace) -> int:
    kb = load_yaml()
    out_dir = Path(os.environ.get("IMAGE_DIR", "data/images"))
    out_dir.mkdir(parents=True, exist_ok=True)
    client = httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=30, follow_redirects=True)
    failures = 0
    results = []
    for img in kb.images.values():
        title = "File:" + img["commons_file"]
        params = {"action": "query", "titles": title, "prop": "imageinfo", "format": "json",
                  "iiprop": "url|extmetadata", "iiurlwidth": 960}
        try:
            data = client.get(COMMONS_API, params=params).json()
            page = next(iter(data["query"]["pages"].values()))
            if "missing" in page:
                raise LookupError("file not found on Commons")
            info = page["imageinfo"][0]
            meta = info.get("extmetadata", {})
            licence = meta.get("LicenseShortName", {}).get("value", "")
            if not any(tag in licence.lower() for tag in OK_LICENCES):
                raise LookupError(f"licence not open: {licence!r}")
            local_file = None
            if not args.no_download:
                thumb = info.get("thumburl") or info["url"]
                local_file = f"{img['id']}{Path(thumb).suffix or '.jpg'}"
                resp = client.get(thumb)
                resp.raise_for_status()
                (out_dir / local_file).write_bytes(resp.content)
            status, detail = "ok", meta.get("ImageDescription", {}).get("value", "")[:500]
            url = info.get("descriptionurl")
        except Exception as exc:  # report every image, keep going
            failures += 1
            status, detail, licence, local_file, url = "failed", str(exc), None, None, None
        results.append((img["id"], status, licence, detail))
        print(f"{status:7} {img['id']:24} {licence or ''}  {detail[:90] if status != 'ok' else ''}")
        if db.database_url():
            with db.connect() as conn:
                db.create_schema(conn)
                db.save_image_check(conn, img["id"], status, local_file, licence, url, detail)
    print(f"\n{len(results) - failures} of {len(results)} images confirmed.")
    if failures:
        print("Failed images still show in the story by linking to Commons; fix or replace "
              "their entries in the images.yaml under data/seed.")
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="warstories")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("check").set_defaults(func=cmd_check)
    sub.add_parser("load-seed").set_defaults(func=cmd_load_seed)
    vi = sub.add_parser("verify-images")
    vi.add_argument("--no-download", action="store_true", help="check licences only")
    vi.set_defaults(func=cmd_verify_images)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
