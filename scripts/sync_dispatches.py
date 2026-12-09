import json
import re
import subprocess
from datetime import datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

TARGETS = [
    {
        "incoming": REPO_ROOT / "incoming" / "recipes",
        "dest_dir": REPO_ROOT / "images" / "recipes",
        "web_prefix": "images/recipes",
        "json_path": REPO_ROOT / "data" / "recipes.json",
        "kind": "recipe",
        "slug_prefix": "recipe",
        "label_prefix": "Recipe",
    },
    {
        "incoming": REPO_ROOT / "incoming" / "scorecards",
        "dest_dir": REPO_ROOT / "images" / "scorecards",
        "web_prefix": "images/scorecards",
        "json_path": REPO_ROOT / "data" / "golf-rounds.json",
        "kind": "golf",
        "slug_prefix": "scorecard",
        "label_prefix": "Golf Round",
    },
]

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".heic", ".webp"}


def get_photo_date(path: Path) -> datetime:
    # 1) Try macOS Spotlight metadata
    try:
        out = subprocess.check_output(
            ["mdls", "-raw", "-name", "kMDItemContentCreationDate", str(path)],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
        match = re.match(r"(\d{4}-\d{2}-\d{2})", out)
        if match:
            return datetime.strptime(match.group(1), "%Y-%m-%d")
    except Exception:
        pass

    # 2) Fallback to EXIF creation tag via sips (works even before Spotlight indexes)
    try:
        sips_out = subprocess.check_output(
            ["sips", "-g", "creation", str(path)],
            text=True,
            stderr=subprocess.DEVNULL,
        )
        for line in sips_out.splitlines():
            if "creation:" in line:
                raw = line.split("creation:", 1)[1].strip()
                if raw and raw != "<nil>":
                    return datetime.strptime(raw, "%Y:%m:%d %H:%M:%S")
    except Exception:
        pass

    # 3) Last resort: file modification timestamp
    return datetime.fromtimestamp(path.stat().st_mtime)


def next_available_name(dest_dir: Path, slug_prefix: str, stamp: str) -> str:
    idx = 1
    while True:
        candidate = f"{slug_prefix}-{stamp}-{idx:02d}.jpg"
        if not (dest_dir / candidate).exists():
            return candidate
        idx += 1


def to_jpg(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["sips", "-s", "format", "jpeg", "-s", "formatOptions", "82", str(src), "--out", str(dst)],
        check=True,
        stdout=subprocess.DEVNULL,
    )


def load_json(path: Path) -> list:
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        return []
    return json.loads(path.read_text(encoding="utf-8"))


def process_target(cfg: dict) -> int:
    cfg["incoming"].mkdir(parents=True, exist_ok=True)
    files = [
        p for p in sorted(cfg["incoming"].iterdir())
        if p.is_file() and p.suffix.lower() in IMAGE_EXTS and not p.name.startswith(".")
    ]
    if not files:
        return 0

    items = load_json(cfg["json_path"])
    added = 0

    for src in files:
        dt = get_photo_date(src)
        stamp = dt.strftime("%Y%m%d")
        pretty_date = dt.strftime("%b %d, %Y")
        out_name = next_available_name(cfg["dest_dir"], cfg["slug_prefix"], stamp)
        out_path = cfg["dest_dir"] / out_name
        to_jpg(src, out_path)

        auto_title = f"{cfg['label_prefix']} \u2014 {pretty_date}"
        web_img = f"{cfg['web_prefix']}/{out_name}"

        if cfg["kind"] == "recipe":
            items.insert(0, {
                "title": auto_title,
                "date": pretty_date,
                "category": "Recipe Book",
                "yield": "1 batch",
                "image": web_img,
                "ingredients": "Add ingredients from photo",
                "notes": "Add prep/bake notes from photo."
            })
        else:
            items.insert(0, {
                "course": auto_title,
                "date": pretty_date,
                "score": "\u2014",
                "par": "Par \u2014",
                "image": web_img,
                "notes": "Add scorecard notes from photo."
            })

        src.unlink()
        added += 1

    cfg["json_path"].write_text(json.dumps(items, indent=2) + "\n", encoding="utf-8")
    return added


def main() -> None:
    total = sum(process_target(cfg) for cfg in TARGETS)
    if total == 0:
        print("No new images in incoming/recipes or incoming/scorecards.")
        return

    subprocess.run(["git", "pull", "--rebase", "--autostash", "origin", "main"], cwd=REPO_ROOT, check=True)
    subprocess.run(["git", "add", "images/", "data/"], cwd=REPO_ROOT, check=True)
    subprocess.run(
        ["git", "commit", "-m", f"Add {total} scanned dispatch item(s)"],
        cwd=REPO_ROOT,
        check=True,
    )
    subprocess.run(["git", "push", "origin", "main"], cwd=REPO_ROOT, check=True)
    print(f"Pushed {total} new dispatch item(s) to GitHub.")


if __name__ == "__main__":
    main()
