import json
import os
from collections import defaultdict
from contextlib import contextmanager
from functools import wraps
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock, RLock
from uuid import UUID

from flask import Flask, abort, g, jsonify, render_template, request, url_for

from experiments import EXPERIMENTS, generate_stage, latest_checkpoint, new_experiment
from llm_base import SimulationSetupError
from main import add_post_to_queue, create_data, initial_agent_record, md5_hash, process

app = Flask(__name__)
events_lock = RLock()
archive_locks = {}


@app.before_request
def select_workspace():
    g.experiment = None
    value = (request.view_args or {}).get('experiment_id', request.args.get('experiment'))
    if value is None:
        return
    try:
        experiment_id = UUID(str(value))
    except ValueError:
        return jsonify(error="Unknown local experiment."), 404
    folder = EXPERIMENTS / experiment_id.hex
    if not (folder / 'experiment.json').is_file():
        return jsonify(error="This local experiment could not be found."), 404
    g.experiment = folder
    g.experiment_meta = json.loads((folder / 'experiment.json').read_text(encoding='utf-8'))


def topic_events():
    if g.experiment:
        return [g.experiment_meta['event']]
    return load_events(project_events_file)


def checkpoint():
    return latest_checkpoint(g.experiment) if g.experiment else (Path('Output'), 0)


def archive_lock(event_id):
    with events_lock:
        return archive_locks.setdefault((g.experiment, event_id), Lock())


def load_tweets(filename):
    return preprocess_tweets(load_records(filename))


def load_events(filename):
    with events_lock:
        if os.path.exists(filename):
            with open(filename, 'r', encoding='utf-8') as f:
                return [line.strip() for line in f]
    return []


@contextmanager
def atomic_writer(filename):
    f = NamedTemporaryFile(mode='w', encoding='utf-8', dir=Path(filename).parent, delete=False)
    tmp = Path(f.name)
    try:
        with f:
            yield f
        tmp.replace(filename)
    finally:
        tmp.unlink(missing_ok=True)


def load_records(filename):
    if os.path.exists(filename):
        with open(filename, 'r', encoding='utf-8') as f:
            return json.load(f)
    return []


def save_records(filename, records):
    with atomic_writer(filename) as f:
        json.dump(records, f, ensure_ascii=False, indent=4)


def preprocess_tweets(tweets):
    tweet_dict = {}
    root_tweets = []
    max_depth = 0

    for tweet in tweets:
        tweet['comments'] = []
        tweet_dict[tweet['hash_id']] = tweet
        if tweet['depth'] > max_depth:
            max_depth = tweet['depth']

    for tweet in tweets:
        if tweet['reply_to_hash_id'] is None:
            root_tweets.append(tweet)
        else:
            parent = tweet_dict.get(tweet['reply_to_hash_id'])
            if parent:
                parent['comments'].append(tweet)

    for tweet in root_tweets:
        tweet['total_comments'] = count_comments(tweet)

    return root_tweets, max_depth


def count_comments(tweet):
    total = len(tweet['comments'])
    for comment in tweet['comments']:
        total += count_comments(comment)
    return total


legacy_project_id = '4dd1419ab4d3b7ffa58d346f2967fdad'
project_tweets_file = f'Output/Tweets/tweets_{legacy_project_id}.json'
project_events_file = 'Output/events.txt'
project_agents_file = f'Output/Agents/agents_{legacy_project_id}.json'
featured_event = "Which tastes better: sweet zongzi or savory zongzi?"
profile_fields = ('name', 'occupation', 'experience', 'character', 'interest')
with (Path(__file__).parent / 'static/media/avatars/profiles.json').open(encoding='utf-8') as f:
    portraits = {signature: portrait for portrait, signatures in json.load(f).items() for signature in signatures}


def public_profiles(agents):
    profiles = []
    for agent in agents:
        fields = [agent.get(key) for key in profile_fields]
        signature = md5_hash(json.dumps(fields, ensure_ascii=False))
        profile = dict(zip(profile_fields, fields))
        profile.update(online=agent.get('online'), portrait=portraits.get(signature))
        profiles.append(profile)
    return profiles


def read_topic(root, event_id, public=True, completed=0):
    records = load_records(root / 'Tweets' / f'tweets_{event_id}.json')
    if public:
        fields = ('hash_id', 'reply_to_hash_id', 'content', 'author', 'tweet_time', 'likes', 'depth')
        records = [{key: post[key] for key in fields if key in post} for post in records]
    tweets, depth = preprocess_tweets(records)
    agents = load_records(root / 'Agents' / f'agents_{event_id}.json')
    return {'tweets': tweets, 'agents': public_profiles(agents) if public else agents,
            'max_depth': max(depth, completed)}


def render_feed(events, event, data, static_demo=False):
    mode = 'static' if static_demo else ('experiment' if g.experiment else 'archive')
    experiment_id = g.experiment.name if mode == 'experiment' else None
    home = './' if static_demo else request.script_root + '/'
    if experiment_id:
        home = url_for('experiment_home', experiment_id=UUID(experiment_id))
    asset_base = 'static/' if static_demo else url_for('static', filename='')
    available = []
    if not static_demo:
        for path in EXPERIMENTS.glob('*/experiment.json'):
            try:
                identifier = UUID(path.parent.name)
                meta = json.loads(path.read_text(encoding='utf-8'))
                available.append({'event': meta['event'], 'created': meta['created'],
                                  'url': url_for('experiment_home', experiment_id=identifier)})
            except (ValueError, KeyError, TypeError, OSError):
                continue  # Other runs in this directory may not be viewer experiments.
        available.sort(key=lambda exp: exp['created'], reverse=True)
    feed = {**data, 'events': events, 'event': event, 'topic_ids': {name: md5_hash(name) for name in events},
            'mode': mode, 'home': home, 'assets': asset_base, 'experiment': experiment_id, 'experiments': available}
    return render_template('index.html', feed=feed)


@app.route('/')
@app.route('/simulation')
@app.route('/experiments/<uuid:experiment_id>/', endpoint='experiment_home')
def show_default_tweets(experiment_id=None):
    events = topic_events()
    event = featured_event if featured_event in events else next(iter(events), None)
    if event is None:
        return render_feed(events, None, {'tweets': [], 'agents': [], 'max_depth': 0})
    return render_project(events, event, md5_hash(event))


@app.route('/project/<project_name>')
def show_project_tweets(project_name):
    if len(project_name) != 32 or any(c not in '0123456789abcdef' for c in project_name):
        abort(404)
    events = topic_events()
    event = next((name for name in events if md5_hash(name) == project_name), None)
    return render_project(events, event, project_name)


def render_project(events, event, project_name):
    with archive_lock(project_name):
        root, completed = checkpoint()
        data = read_topic(root, project_name, completed=completed)
    return render_feed(events, event, data)


@app.route('/tweets', methods=['POST'])
def show_tweets():
    tweets_json = request.json
    tweets, max_depth = preprocess_tweets(tweets_json)
    events = load_events(project_events_file)
    with archive_lock(legacy_project_id):
        agents = load_records(project_agents_file)
    return render_feed(events, None, {'tweets': tweets, 'agents': public_profiles(agents), 'max_depth': max_depth})


@app.route('/api/tweets', methods=['GET'])
def get_tweets():
    with archive_lock(legacy_project_id):
        tweets, max_depth = load_tweets(project_tweets_file)
    return jsonify(tweets)


@app.route('/api/events', methods=['POST'])
def save_events_api():
    if g.experiment:
        return jsonify(error="A local experiment has one discussion topic."), 400
    data = request.json
    events = data.get('events')
    if (not isinstance(events, list)
            or any(not isinstance(e, str) or not e or e != e.strip() or e.splitlines() != [e] for e in events)
            or len(events) != len(set(events))):
        return jsonify(error="Enter a unique, single-line name for each topic."), 400
    with events_lock:
        if 'previous_events' in data and data['previous_events'] != load_events(project_events_file):
            return jsonify(error="The topic list changed. Reload the page and try again."), 409
        with atomic_writer(project_events_file) as f:
            f.writelines(event + '\n' for event in events)
    return jsonify({"message": "Events saved successfully!"})


@app.route('/api/event_data', methods=['POST'])
def get_event_data():
    event = request.json.get('event', '')
    if isinstance(event, int):
        events = topic_events()
        if not 1 <= event <= len(events):
            return jsonify(error="Choose an existing topic."), 400
        event = events[event - 1]
    if not isinstance(event, str) or not event.strip():
        return jsonify(error="Enter a topic."), 400
    event_hash = md5_hash(event)
    public = request.args.get('view') == 'feed'
    if (g.experiment or public) and event not in topic_events():
        return jsonify(error="This topic is no longer in the list."), 404
    with archive_lock(event_hash):
        root, completed = checkpoint()
        if not public and (not (root / 'Agents' / f'agents_{event_hash}.json').is_file()
                           or not (root / 'Tweets' / f'tweets_{event_hash}.json').is_file()):
            create_data(event_hash, root)
        data = read_topic(root, event_hash, public=public, completed=completed)
    return jsonify(data)


@app.post('/api/experiments')
def start_experiment():
    data = request.get_json()
    event = data.get('event') if isinstance(data, dict) else None
    if not isinstance(event, str) or not event.strip() or event.strip().splitlines() != [event.strip()]:
        return jsonify(error="Enter a single-line discussion topic."), 400
    event = event.strip()
    if data.get('fresh') is True:
        experiment_id = new_experiment(event)
    else:
        if event not in topic_events():
            return jsonify(error="Choose a topic from the archive."), 404
        key = md5_hash(event)
        with archive_lock(key):
            source, completed = checkpoint()
            tweets = load_records(source / 'Tweets' / f'tweets_{key}.json')
            depth = max((tweet['depth'] for tweet in tweets), default=0)
            experiment_id = new_experiment(event, source, max(depth, completed))
    return jsonify(url=url_for('experiment_home', experiment_id=experiment_id)), 201


def with_selected_event(handler):
    @wraps(handler)
    def wrapped():
        events = topic_events()
        event = request.args.get('event')
        if event is None:  # Older clients select topics by one-based position.
            index = request.args.get('project_name', type=int)
            if index is None or not 1 <= index <= len(events):
                return jsonify(error="Choose an existing topic."), 400
            event = events[index - 1]
        if event not in events:
            return jsonify(error="This topic was removed. Reload the page to choose another."), 409
        with archive_lock(md5_hash(event)):
            return handler(event)
    return wrapped


@app.route('/api/update_agent', methods=['POST'])
@with_selected_event
def update_agent(event):
    data = request.json
    agents_file = checkpoint()[0] / 'Agents' / f'agents_{md5_hash(event)}.json'

    agents = load_records(agents_file)
    for agent in agents:
        if agent['name'] == data.get('name'):
            for field in ('occupation', 'experience', 'character', 'interest', 'online'):
                if field in data:
                    agent[field] = data[field]
            break
    else:
        return jsonify({"error": "Agent not found in this discussion."}), 404

    save_records(agents_file, agents)
    return jsonify({"message": "Agent updated successfully!"})


@app.route('/api/delete_agent', methods=['POST'])
@with_selected_event
def delete_agent(event):
    data = request.json
    agents_file = checkpoint()[0] / 'Agents' / f'agents_{md5_hash(event)}.json'

    agents = load_records(agents_file)
    agent_name = data.get('name')

    agents = [agent for agent in agents if agent['name'] != agent_name]

    save_records(agents_file, agents)
    return jsonify({"message": "Agent deleted successfully!"})


@app.route('/api/add_agent', methods=['POST'])
@with_selected_event
def add_agent(event):
    data = request.json
    agents_file = checkpoint()[0] / 'Agents' / f'agents_{md5_hash(event)}.json'

    agents = load_records(agents_file)
    if not data.get('name') or any(agent['name'] == data['name'] for agent in agents):
        return jsonify({"error": "Choose a unique name for this agent."}), 400
    agents.append(initial_agent_record(data, online=False))

    save_records(agents_file, agents)
    return jsonify({"message": "Agent added successfully!"})


@app.route('/api/toggle_online_agent', methods=['POST'])
@with_selected_event
def toggle_online_agent(event):
    data = request.json
    agents_file = checkpoint()[0] / 'Agents' / f'agents_{md5_hash(event)}.json'

    agents = load_records(agents_file)
    agent_name = data.get('name')
    online_status = data.get('online')

    for agent in agents:
        if agent['name'] == agent_name:
            agent['online'] = online_status
            break

    save_records(agents_file, agents)
    return jsonify({"message": "Agent online status updated successfully!"})


@app.route('/api/simulate', methods=['POST'])
@with_selected_event
def simulate(event):
    data = request.json
    try:
        current_depth = int(data['depth'])
        if current_depth < 1:
            raise ValueError
    except (KeyError, TypeError, ValueError):
        return jsonify(error="Choose a positive stage number."), 400
    if 'previous_depth' in data or g.experiment:
        root, completed = checkpoint()
        tweets = load_records(root / 'Tweets' / f'tweets_{md5_hash(event)}.json')
        saved_depth = max(completed, max((tweet['depth'] for tweet in tweets), default=0))
        if data.get('previous_depth', saved_depth) != saved_depth or current_depth != saved_depth + 1:
            return jsonify(error="The stage changed. Reload the topic before generating another stage."), 409

    try:
        if g.experiment:
            result = generate_stage(g.experiment, event, current_depth)
        else:
            result = process(event, current_depth)
    except SimulationSetupError as exc:
        return jsonify({"error": str(exc)}), 503

    print(f'Simulation completed for event: {event} at depth: {current_depth}')

    return jsonify({"message": "Simulation completed!", "result": result})


@app.route('/api/add_post_to_queue', methods=['POST'])
@with_selected_event
def add_post(event):
    data = request.json
    author = data.get('author')
    content = data.get('content')

    if not all(isinstance(value, str) and value.strip() for value in (author, content)):
        return jsonify(error="Enter a display name and a post."), 400
    root, completed = checkpoint()
    add_post_to_queue(event, content, author, root, completed if g.experiment else None)

    return jsonify({"message": "Post added successfully!"})


@app.route('/api/delete_post', methods=['POST'])
@with_selected_event
def delete_post(event):
    hash_id = request.json.get('hash_id')
    if not isinstance(hash_id, str) or not hash_id:
        return jsonify(error="Choose a post to delete."), 400
    event_id = md5_hash(event)
    root, _ = checkpoint()
    tweets_file = root / 'Tweets' / f'tweets_{event_id}.json'
    queue_file = root / 'GlobalContext' / f'global_queue_{event_id}.json'
    tweets = load_records(tweets_file)
    children = defaultdict(list)
    for tweet in tweets:
        children[tweet['reply_to_hash_id']].append(tweet['hash_id'])
    removed = set()
    pending = [hash_id]
    while pending:
        current = pending.pop()
        if current not in removed:
            removed.add(current)
            pending.extend(children.get(current, ()))

    # Keep the parent links available for a retry until the queue has been updated.
    queue = load_records(queue_file)
    remaining_queue = [entry for entry in queue if entry[2] not in removed]
    if len(remaining_queue) != len(queue):
        save_records(queue_file, remaining_queue)
    remaining_tweets = [tweet for tweet in tweets if tweet['hash_id'] not in removed]
    if len(remaining_tweets) != len(tweets):
        for tweet in remaining_tweets:
            tweet.pop('comments', None)
            tweet.pop('total_comments', None)
        save_records(tweets_file, remaining_tweets)

    return jsonify({"message": "Post deleted successfully!"})


if __name__ == '__main__':
    app.run(debug=False, port=7382)
