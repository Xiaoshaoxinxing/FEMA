<h1 align="center">
  FEMA<br>
  <sub>Emotion-Driven Personification in Generative&nbsp;Agents</sub>
</h1>

<p align="center">
  Sihan&nbsp;Shao · Xinshan&nbsp;Qin · Shuangjin&nbsp;Wu · Guanhua&nbsp;Lin · Yu&nbsp;Zhang · Lizhe&nbsp;Chen
</p>

<p align="center">🎉 <strong>Our paper was accepted at IJCNN 2025!</strong></p>

<p align="center">
  <a href="https://doi.org/10.1109/IJCNN64981.2025.11229401">Paper</a> &ensp;
  <a href="https://xiaoshaoxinxing.github.io/FEMA/">Replay&nbsp;the&nbsp;feed</a> &ensp;
  <a href="#generate-a-conversation">Simulation</a> &ensp;
  <a href="#citation">BibTeX</a>
</p>

FEMA simulates how agents with different personalities react to the same event. Each agent weighs a post’s importance and emotional intensity, then draws on memory, mood, and feelings toward the author to respond.

<p align="center">
  <img src="docs/feed-preview.webp" width="82%" alt="The FEMA Social feed shows the sweet or savory zongzi debate, with stage replay controls on the left and six agent profiles on the right.">
  <br>
  <em>Six agents debate sweet and savory zongzi in one of FEMA’s 16 archived conversations.</em>
</p>

## Explore a saved conversation

[Open FEMA Social](https://xiaoshaoxinxing.github.io/FEMA/) to explore the 16 archived discussions in your browser. The featured conversation follows six agents debating sweet and savory zongzi. Choose a stage to see how many entries it added, or select **Jump to first** to find the earliest one. Each post and reply has a copy-link button that opens the same topic, stage and thread. Bookmarks are saved in the current browser.

To run the viewer locally, clone the repository and create an environment with Python 3.10 or 3.11.

```sh
git clone https://github.com/Xiaoshaoxinxing/FEMA.git
cd FEMA
python -m venv .venv
```

Activate it with `source .venv/bin/activate` on macOS/Linux or `.\.venv\Scripts\Activate.ps1` in Windows PowerShell. Then run these commands from the repository root.

```sh
python -m pip install Flask
python server.py
```

Open [the local viewer](http://127.0.0.1:7382/). **Start experiment** copies a topic’s latest saved checkpoint. In that copy you can edit agents, publish a post, and use **Generate stage** with your configured model. Reopen your copies under **Explore topics → Local experiments**. Browsing the bundled events works offline after installation and requires no API key.

The illustrated NPC portraits are matched to the archived name, occupation, background, personality and interests. Unmatched profiles display initials. The cover and portraits are generated artwork for the viewer.

## Generate a conversation

Install the simulation dependencies in the same environment.

```sh
python -m pip install -r requirements.txt
```

Set `OPENAI_API_KEY` in the terminal that will run the simulation or start the Flask server. To select a chat model available to your account, set `FEMA_CHAT_MODEL`. The original code's default is `gpt-3.5-turbo`.

| Shell | API key | Optional chat model |
| --- | --- | --- |
| macOS/Linux | `export OPENAI_API_KEY="your-key"` | `export FEMA_CHAT_MODEL="your-model-id"` |
| Windows PowerShell | `$env:OPENAI_API_KEY = "your-key"` | `$env:FEMA_CHAT_MODEL = "your-model-id"` |

The first generation loads the [all-MiniLM-L6-v2 sentence encoder](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2). FEMA uses a local copy in `Models/all-MiniLM-L6-v2/` when present and otherwise lets Sentence Transformers download and cache it. To use a copy elsewhere, set `FEMA_EMBEDDING_MODEL` to its directory. Use the same encoder when continuing a run so that new and stored vectors share an embedding space.

```sh
python main.py --list-events
python main.py --event-index 12 --depth 1 --output-dir runs/zongzi
python main.py --event-index 12 --depth 2 --output-dir runs/zongzi
```

Each command with an event generates **one stage** and makes chat API calls. Stage 2 reads the checkpoint written by stage 1. A fresh output directory starts with the three profiles in `config.py`. The six profiles used in the saved zongzi conversation are in its archived agent checkpoint. To try your own prompt, pass the event text directly.

```sh
python main.py --event "A neighborhood library has opened." --depth 1
```

The CLI writes to `runs/` by default and prints the event ID and output directory. Use a fresh directory for an independent run. Random agent selection and model responses can change the conversation across runs. The local viewer saves experiments under `runs/experiments/`, with a checkpoint directory for each completed stage. The original research API still addresses `Output/` when called directly without an experiment ID.

## Code and saved data

| Path | Contents |
| --- | --- |
| [agent_emotional.py](agent_emotional.py) | Observation, memory retrieval, reflection, and generation of posts and replies |
| [config.py](config.py) | Default agent profiles for new runs |
| [main.py](main.py) | Stage execution, checkpoint loading and saving, and CLI |
| [llm_base.py](llm_base.py) | Chat model configuration and requests |
| [Output/events.txt](Output/events.txt) | Event text in the same order as the viewer |
| [Output/Agents](Output/Agents) | Agent profiles, memories, embeddings, moods, and feelings |
| [Output/Tweets](Output/Tweets) | Posts and replies linked by `hash_id` and `reply_to_hash_id` |
| [Output/GlobalContext](Output/GlobalContext) | Pending events and virtual time |

Checkpoint filenames share the MD5 hash of the UTF-8 event text. For example, the zongzi event has ID `c848d08bc04917789dfbdefcd85db9d8`. Its [agent checkpoint](Output/Agents/agents_c848d08bc04917789dfbdefcd85db9d8.json) and [conversation](Output/Tweets/tweets_c848d08bc04917789dfbdefcd85db9d8.json) can also be inspected directly.

With the simulation dependencies installed, run `python -m unittest discover -s tests -v` to check archive replay, checkpoint restoration, and online-agent selection. These tests run locally without model downloads or chat API calls.

To build the hosted reader from the archived topics, install Flask and run `python export_demo.py --output site`. Publish the contents of `site/` on a static host, or preview them with `python -m http.server --directory site`.

The browser regression test opens shared replies in independent desktop and mobile sessions. With the preview server running, execute the following from the repository root.

```sh
npm install --prefix tests/browser --no-save --package-lock=false playwright
npm exec --prefix tests/browser -- playwright install chromium
node tests/browser/reader.cjs http://localhost:8000/
```

## Citation

```bibtex
@inproceedings{shao2025fema,
  author    = {Sihan Shao and Xinshan Qin and Shuangjin Wu and Guanhua Lin and Yu Zhang and Lizhe Chen},
  title     = {{FEMA}: Emotion-Driven Personification in Generative Agents},
  booktitle = {2025 International Joint Conference on Neural Networks (IJCNN)},
  year      = {2025},
  pages     = {1--10},
  doi       = {10.1109/IJCNN64981.2025.11229401}
}
```

## License

FEMA is distributed under the [MIT License](LICENSE). The viewer bundles [DM Sans](static/vendor/dm-sans/OFL.txt) and [Bootstrap Icons](static/vendor/bootstrap-icons/LICENSE).
