# FEMA: Emotion-Driven Personification in Generative Agents

**IJCNN 2025** · Sihan Shao, Xinshan Qin, Shuangjin Wu, Guanhua Lin, Yu Zhang, and Lizhe Chen · [Paper (DOI)](https://doi.org/10.1109/IJCNN64981.2025.11229401)

FEMA simulates how people with different personalities respond to the same event on a social feed. Each agent scores what it observes for importance and emotional intensity, retrieves relevant memories, and uses its mood and feelings toward other agents to shape what it writes. The repository includes the simulation code and saved conversations for 16 events.

## Explore a saved conversation

From a terminal with Python 3.10 or 3.11, clone the repository and create an environment.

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

Open [the local viewer](http://127.0.0.1:7382/). Under **What's happening**, select event **12**, “Which tastes better: sweet zongzi or savory zongzi?” The saved conversation has six agents and 48 posts and replies through stage 5. Expand a comment count to read a thread, or lower **Process Stage** to see its earlier exchanges. Browsing the bundled events works offline after installation and requires no API key.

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

The CLI writes to `runs/` by default and prints the event ID and output directory. Use a fresh directory for an independent run. Random agent selection and model responses can change the conversation across runs. The web interface reads and writes `Output/`, so edits or new generation in the viewer update that local copy.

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

FEMA is distributed under the [MIT License](LICENSE). The viewer includes [jQuery 3.6.0 and its license](static/vendor/jquery/LICENSE.txt).
