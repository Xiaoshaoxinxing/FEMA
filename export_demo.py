"""Build the public, read-only archive for a static web host."""

import argparse
import json
import shutil
from pathlib import Path

from server import app, featured_event, load_events, md5_hash, read_topic, render_feed


def export_demo(destination):
    repository = Path(__file__).resolve().parent
    source = repository / "Output"
    events = load_events(source / "events.txt")
    if not events:
        raise ValueError("No archived topics are listed in Output/events.txt.")
    landing = featured_event if featured_event in events else events[0]
    portraits = set()
    data_dir = destination / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    for event in events:
        event_id = md5_hash(event)
        for group, prefix in (("Agents", "agents"), ("Tweets", "tweets")):
            if not (source / group / f"{prefix}_{event_id}.json").is_file():
                raise FileNotFoundError(f"Missing {group} checkpoint for {event}")
        data = read_topic(source, event_id)
        (data_dir / f"{event_id}.json").write_text(
            json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        portraits.update(a["portrait"] for a in data["agents"] if a["portrait"])
        if event == landing:
            with app.test_request_context():
                html = render_feed(events, event, data, static_demo=True)
            (destination / "index.html").write_text(html, encoding="utf-8")

    assets = destination / "static"
    (assets / "media/avatars").mkdir(parents=True, exist_ok=True)
    for item in ("script.js", "style.css", "media/zongzi.webp"):
        shutil.copyfile(repository / "static" / item, assets / item)
    shutil.copytree(repository / "static/vendor", assets / "vendor", dirs_exist_ok=True)
    for portrait in portraits:
        name = Path("media/avatars") / f"{portrait}.webp"
        shutil.copyfile(repository / "static" / name, assets / name)
    shutil.copyfile(repository / "LICENSE", destination / "LICENSE")
    (destination / ".nojekyll").touch()
    print(f"Exported {len(events)} discussions to {destination}.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("site"))
    export_demo(parser.parse_args().output)
