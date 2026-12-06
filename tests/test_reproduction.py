import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np

from config import default_agents_list, get_depth, init_depth
from llm_base import get_client
from main import create_data, filter_agent_experiences, initialize_agents, md5_hash, run_simulation_for_event
from server import app, public_profiles
from utils import GlobalContext, Memory


class ReplayTests(unittest.TestCase):
    def test_portraits_follow_the_archived_profile_across_topics(self):
        def craig_in(event):
            path = Path("Output/Agents") / f"agents_{md5_hash(event)}.json"
            with path.open(encoding="utf-8") as f:
                return next(agent for agent in json.load(f) if agent["name"] == "Conspiracy_Craig")

        activist = craig_in("A new trending topic has emerged: Can AI completely replace humans?")
        blogger = craig_in("The government has announced that it will promote the legalization of cannabis nationwide.")
        actual = public_profiles([activist, blogger, {**activist, "experience": "New biography"}])
        self.assertEqual(actual[0]["portrait"], "conspiracy-craig-environmental-activist")
        self.assertEqual(actual[1]["portrait"], "conspiracy-craig-independent-blogger")
        self.assertIsNone(actual[2]["portrait"])
        self.assertNotIn("experiences", actual[0])

    def test_archived_zongzi_conversation(self):
        with patch("server.create_data", side_effect=AssertionError("missing archive")), app.test_client() as client:
            response = client.post("/api/event_data", json={"event": "Which tastes better: sweet zongzi or savory zongzi?"})
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertEqual(len(data["agents"]), 6)
        self.assertEqual(data["max_depth"], 5)
        self.assertEqual(sum(1 + post["total_comments"] for post in data["tweets"]), 48)

    def test_generation_without_credentials_reports_setup_step(self):
        get_client.cache_clear()
        with patch.dict(os.environ, {"OPENAI_API_KEY": ""}), app.test_client() as client:
            response = client.post("/api/simulate?project_name=12", json={"depth": 1})
        self.assertEqual(response.status_code, 503)
        self.assertIn("OPENAI_API_KEY", response.get_json()["error"])


class FeedEditingTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(directory.name)
        self.events = ["Topic A", "Topic B"]
        for event in self.events:
            create_data(md5_hash(event))
        self.event_list = Path("Output/events.txt")
        self.event_list.write_text("Topic A\nTopic B\n", encoding="utf-8")
        self.client = app.test_client()

    def test_reordering_or_removing_topics_never_redirects_a_post(self):
        data = {"author": "Reader", "content": "A comment about A"}
        selection = {"event": "Topic A", "project_name": 1}
        self.event_list.write_text("Topic B\nTopic A\n", encoding="utf-8")
        response = self.client.post("/api/add_post_to_queue", query_string=selection, json=data)
        self.assertEqual(response.status_code, 200)
        self.event_list.write_text("Topic B\n", encoding="utf-8")
        response = self.client.post("/api/add_post_to_queue", query_string=selection, json=data)
        self.assertEqual(response.status_code, 409)
        for event, expected in [("Topic A", ["A comment about A"]), ("Topic B", [])]:
            archive = self.client.post("/api/event_data", json={"event": event}).get_json()
            self.assertEqual([p["content"] for p in archive["tweets"]], expected)

    def test_stale_topic_list_edit_preserves_the_other_tabs_changes(self):
        response = self.client.post("/api/events", json={"previous_events": self.events, "events": ["Topic A"]})
        self.assertEqual(response.status_code, 200)
        response = self.client.post("/api/events", json={"previous_events": self.events, "events": ["Topic B"]})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.event_list.read_text(encoding="utf-8").splitlines(), ["Topic A"])

    def test_deleting_a_thread_removes_its_descendants_and_pending_events(self):
        event_id = md5_hash("Topic A")
        archive = Path(f"Output/Tweets/tweets_{event_id}.json")
        queue = Path(f"Output/GlobalContext/global_queue_{event_id}.json")

        def post(post_id, parent=None):
            return {"hash_id": post_id, "reply_to_hash_id": parent, "depth": 1, "content": post_id}

        retained = [post("keep"), post("sibling", "keep")]
        posts = [*retained, post("remove", "keep"), post("child", "remove"), post("grandchild", "child")]
        archive.write_text(json.dumps(posts), encoding="utf-8")
        entries = [[p["content"], "2024-01-01 09:00", p["hash_id"], 1] for p in posts]
        queue.write_text(json.dumps(entries), encoding="utf-8")
        for _ in range(2):  # Repeating a deletion leaves the archive and queue consistent.
            response = self.client.post("/api/delete_post?event=Topic+A", json={"hash_id": "remove"})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(json.loads(archive.read_text(encoding="utf-8")), retained)
            self.assertEqual(json.loads(queue.read_text(encoding="utf-8")), entries[:2])
        data = self.client.post("/api/event_data", json={"event": "Topic A"}).get_json()
        self.assertEqual(data["tweets"][0]["total_comments"], 1)

    def test_stale_generation_cannot_replace_a_saved_stage(self):
        archive = Path(f"Output/Tweets/tweets_{md5_hash('Topic A')}.json")
        archive.write_text(json.dumps([{"hash_id": "first", "reply_to_hash_id": None, "depth": 1}]), encoding="utf-8")
        with patch("server.process", return_value=None) as generate:
            response = self.client.post("/api/simulate?event=Topic+A", json={"depth": 1, "previous_depth": 0})
            self.assertEqual(response.status_code, 409)
            generate.assert_not_called()
            response = self.client.post("/api/simulate?event=Topic+A", json={"depth": 2, "previous_depth": 1})
            self.assertEqual(response.status_code, 200)
            generate.assert_called_once_with("Topic A", 2)


class MemoryTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(init_depth, get_depth())
        init_depth(3)
        self.record = {
            "content": "A new library opened.", "importance": 5,
            "event_time": "2024-01-01 09:00", "emotion_type": "happy",
            "emotion_intensity": 4, "depth": 1, "embedding": [0.3, 0.7],
        }

    def test_restoring_an_earlier_stage_reuses_the_saved_vector_and_depth(self):
        with patch("utils.get_embedding_model", side_effect=AssertionError("unexpected encoding")):
            memory = Memory.from_dict(self.record)
            self.assertEqual(memory.to_dict(), self.record)
            agent = initialize_agents(default_agents_list[:1], GlobalContext("test"))[0]
            agent.experiences = {"saved": memory}
            filter_agent_experiences([agent], 2)
            self.assertIn("saved", agent.experiences)

    def test_missing_vector_is_encoded_once(self):
        encoder = Mock()
        encoder.encode.return_value = np.array([0.3, 0.7])
        with patch("utils.get_embedding_model", return_value=encoder):
            memory = Memory.from_dict({**self.record, "embedding": None})
        encoder.encode.assert_called_once_with(self.record["content"])
        self.assertEqual(memory.to_dict(), self.record)

    def test_only_online_agents_seed_the_feed(self):
        context = GlobalContext("test")
        active, offline = Mock(online=True), Mock(online=False)
        context.agents = [active, offline]
        active.force_post_tweet.return_value = ("A post", "post-id")
        run_simulation_for_event("test", context)
        active.force_post_tweet.assert_called_once_with("test")
        offline.force_post_tweet.assert_not_called()
        offline.react_to_event.assert_not_called()
