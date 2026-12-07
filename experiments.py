"""Local, single-topic experiments. Completed stages are published as directories."""

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from main import create_data, md5_hash, process


EXPERIMENTS = Path("runs/experiments")


def latest_checkpoint(folder):
    depth = max(int(p.name) for p in folder.iterdir() if p.name.isdecimal() and p.is_dir())
    return folder / str(depth), depth


def copy_checkpoint(source, destination, event_id):
    for category, prefix in (("Agents", "agents"), ("Tweets", "tweets"),
                             ("GlobalContext", "global_queue"), ("GlobalContext", "virtual_time")):
        name = Path(category) / f"{prefix}_{event_id}.json"
        (destination / category).mkdir(parents=True, exist_ok=True)
        if (source / name).is_file():
            shutil.copyfile(source / name, destination / name)


def new_experiment(event, source=None, depth=0):
    experiment_id = uuid4()
    event_id = md5_hash(event)
    EXPERIMENTS.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=EXPERIMENTS) as tmp:
        folder = Path(tmp) / "experiment"
        checkpoint = folder / str(depth)
        if source is not None:
            copy_checkpoint(source, checkpoint, event_id)
        create_data(event_id, checkpoint)
        metadata = {"event": event, "created": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        (folder / "experiment.json").write_text(json.dumps(metadata, ensure_ascii=False), encoding="utf-8")
        folder.rename(EXPERIMENTS / experiment_id.hex)
    return experiment_id


def generate_stage(folder, event, depth):
    source, previous = latest_checkpoint(folder)
    if depth != previous + 1:
        raise ValueError("Generate the next stage from the latest checkpoint.")
    with TemporaryDirectory(dir=folder) as tmp:
        checkpoint = Path(tmp) / "checkpoint"
        copy_checkpoint(source, checkpoint, md5_hash(event))
        process(event, depth, checkpoint)
        checkpoint.rename(folder / str(depth))
