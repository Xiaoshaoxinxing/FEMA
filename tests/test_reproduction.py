import os
import json
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np

from config import default_agents_list, get_depth, init_depth
from llm_base import get_client
from main import filter_agent_experiences, initialize_agents, run_simulation_for_event
from server import app, public_profiles
from utils import GlobalContext, Memory


class ReplayTests(unittest.TestCase):
    def test_portraits_follow_the_archived_profile_across_topics(self):
        profiles = {}
        for path in Path("Output/Agents").glob("agents_*.json"):
            for agent in json.loads(path.read_text(encoding="utf-8")):
                if agent["name"] == "Conspiracy_Craig":
                    profiles[agent["occupation"]] = agent
        activist = profiles["Environmental Activist"]
        blogger = profiles["Independent Blogger"]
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
