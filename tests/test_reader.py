import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import UUID

from experiments import EXPERIMENTS, latest_checkpoint
from export_demo import export_demo
from llm_base import SimulationSetupError
from main import create_data, initial_agent_record, md5_hash
from server import app
from utils import GlobalContext


class ExperimentTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(directory.name)
        self.event = "A public garden opened"
        self.event_id = md5_hash(self.event)
        self.tweets = Path("Tweets") / f"tweets_{self.event_id}.json"
        create_data(self.event_id)
        Path("Output/events.txt").write_text(self.event + "\n", encoding="utf-8")
        self.post = {"hash_id": "first", "reply_to_hash_id": None, "depth": 2, "author": "Reader",
                     "content": "The garden is open.", "tweet_time": "2024-01-01 09:00", "likes": []}
        (Path("Output") / self.tweets).write_text(json.dumps([self.post]), encoding="utf-8")
        self.client = app.test_client()
        response = self.client.post("/api/experiments", json={"event": self.event})
        self.assertEqual(response.status_code, 201)
        url = response.get_json()["url"]
        self.assertEqual(self.client.get(url).status_code, 200)
        experiment_id = UUID(url.split("/")[-2]).hex
        self.folder = EXPERIMENTS / experiment_id
        self.selection = {"experiment": experiment_id, "event": self.event}

    def simulate(self):
        return self.client.post("/api/simulate", query_string=self.selection, json={"depth": 3, "previous_depth": 2})

    def test_posts_and_generations_only_change_the_local_copy(self):
        response = self.client.post("/api/add_post_to_queue", query_string=self.selection,
                                    json={"author": "Visitor", "content": "I saw a bird."})
        self.assertEqual(response.status_code, 200)
        with patch("experiments.process", return_value=None):
            self.assertEqual(self.simulate().status_code, 200)
            self.assertEqual(self.simulate().status_code, 409)
        feed = self.client.post("/api/event_data", query_string={**self.selection, "view": "feed"},
                                json={"event": self.event}).get_json()
        self.assertEqual(feed["max_depth"], 3)  # A completed stage may produce zero posts.
        self.assertEqual(len(feed["tweets"]), 2)
        self.assertEqual(json.loads((Path("Output") / self.tweets).read_text("utf-8")), [self.post])

    def test_failed_generation_discards_partial_checkpoint(self):
        def fail(event, depth, destination):
            (destination / self.tweets).write_text("[]", encoding="utf-8")
            raise SimulationSetupError("Test generation stopped")

        with patch("experiments.process", side_effect=fail):
            self.assertEqual(self.simulate().status_code, 503)
        root, stage = latest_checkpoint(self.folder)
        self.assertEqual(stage, 2)
        self.assertEqual(json.loads((root / self.tweets).read_text("utf-8")), [self.post])
        self.assertFalse((self.folder / "3").exists())

    def test_unknown_experiment_never_falls_back_to_the_archive(self):
        response = self.client.post("/api/delete_post", query_string={**self.selection, "experiment": "missing"},
                                    json={"hash_id": "first"})
        self.assertEqual(response.status_code, 404)
        self.assertEqual(json.loads((Path("Output") / self.tweets).read_text("utf-8")), [self.post])


class StaticReaderTests(unittest.TestCase):
    def test_all_listed_topics_export_public_fields_and_local_assets(self):
        repository = Path(__file__).resolve().parents[1]
        events = (repository / "Output/events.txt").read_text("utf-8").splitlines()
        with tempfile.TemporaryDirectory() as directory:
            site = Path(directory)
            export_demo(site)
            self.assertEqual({p.stem for p in (site / "data").glob("*.json")}, {md5_hash(e) for e in events})
            for event in events:
                data = json.loads((site / "data" / f"{md5_hash(event)}.json").read_text("utf-8"))
                for agent in data["agents"]:
                    self.assertEqual(set(agent), {"name", "occupation", "experience", "character", "interest",
                                                  "online", "portrait"})
                    if agent["portrait"]:
                        self.assertTrue((site / "static/media/avatars" / (agent["portrait"] + ".webp")).is_file())
            self.assertIn('href="static/style.css"', (site / "index.html").read_text("utf-8"))


class LegacyExperimentTests(unittest.TestCase):
    def test_reflect_with_an_unnamed_profile_and_legacy_empty_feelings(self):
        from agent_emotional import Agent

        context = GlobalContext("A new garden")
        record = {**initial_agent_record({"name": "Reader"}), "feelings": "None"}
        reader = Agent.from_dict(record, context)
        context.agents = [reader, Agent.from_dict({**record, "name": None, "online": None}, context)]
        self.assertEqual(reader.feelings, {})
        with patch("agent_emotional.Memory"), patch("agent_emotional.send_message",
                side_effect=["What happened?", "A garden opened.", "Curious."]):
            reader.reflect(context.event)
        self.assertEqual(reader.mood, "Curious.")
