import json
import os
from collections import defaultdict
from contextlib import contextmanager
from functools import wraps
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock, RLock

from flask import Flask, request, render_template, jsonify

from llm_base import SimulationSetupError
from main import add_post_to_queue, create_data, initial_agent_record, md5_hash, process

app = Flask(__name__)
events_lock = RLock()
archive_locks = {}


def archive_lock(event_id):
    with events_lock:
        return archive_locks.setdefault(event_id, Lock())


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


def render_feed(events, event, tweets, agents, max_depth):
    return render_template('index.html', feed={
        'events': events, 'event': event, 'tweets': tweets,
        'agents': public_profiles(agents), 'max_depth': max_depth,
    })


@app.route('/')
@app.route('/simulation')
def show_default_tweets():
    events = load_events(project_events_file)
    event = featured_event if featured_event in events else next(iter(events), None)
    if event is None:
        return render_feed(events, None, [], [], 0)
    return render_project(events, event, md5_hash(event))


@app.route('/project/<project_name>')
def show_project_tweets(project_name):
    events = load_events(project_events_file)
    event = next((name for name in events if md5_hash(name) == project_name), None)
    return render_project(events, event, project_name)


def render_project(events, event, project_name):
    with archive_lock(project_name):
        tweets, max_depth = load_tweets(f'Output/Tweets/tweets_{project_name}.json')
        agents = load_records(f'Output/Agents/agents_{project_name}.json')
    return render_feed(events, event, tweets, agents, max_depth)


@app.route('/tweets', methods=['POST'])
def show_tweets():
    tweets_json = request.json
    tweets, max_depth = preprocess_tweets(tweets_json)
    events = load_events(project_events_file)
    with archive_lock(legacy_project_id):
        agents = load_records(project_agents_file)
    return render_feed(events, None, tweets, agents, max_depth)


@app.route('/api/tweets', methods=['GET'])
def get_tweets():
    with archive_lock(legacy_project_id):
        tweets, max_depth = load_tweets(project_tweets_file)
    return jsonify(tweets)


@app.route('/api/events', methods=['POST'])
def save_events_api():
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
        events = load_events(project_events_file)
        if not 1 <= event <= len(events):
            return jsonify(error="Choose an existing topic."), 400
        event = events[event - 1]
    if not isinstance(event, str) or not event.strip():
        return jsonify(error="Enter a topic."), 400
    event_hash = md5_hash(event)
    tweets_file = f'Output/Tweets/tweets_{event_hash}.json'
    agents_file = f'Output/Agents/agents_{event_hash}.json'

    with archive_lock(event_hash):
        if not os.path.exists(tweets_file) or not os.path.exists(agents_file):
            create_data(event_hash)
        tweets, max_depth = load_tweets(tweets_file)
        agents = load_records(agents_file)
    if request.args.get('view') == 'feed':
        agents = public_profiles(agents)
    return jsonify({"tweets": tweets, "agents": agents, "max_depth": max_depth})


def with_selected_event(handler):
    @wraps(handler)
    def wrapped():
        events = load_events(project_events_file)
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
    agents_file = f'Output/Agents/agents_{md5_hash(event)}.json'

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
    agents_file = f'Output/Agents/agents_{md5_hash(event)}.json'

    agents = load_records(agents_file)
    agent_name = data.get('name')

    agents = [agent for agent in agents if agent['name'] != agent_name]

    save_records(agents_file, agents)
    return jsonify({"message": "Agent deleted successfully!"})


@app.route('/api/add_agent', methods=['POST'])
@with_selected_event
def add_agent(event):
    data = request.json
    agents_file = f'Output/Agents/agents_{md5_hash(event)}.json'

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
    agents_file = f'Output/Agents/agents_{md5_hash(event)}.json'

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
    if 'previous_depth' in data:
        tweets = load_records(f'Output/Tweets/tweets_{md5_hash(event)}.json')
        saved_depth = max((tweet['depth'] for tweet in tweets), default=0)
        if data['previous_depth'] != saved_depth or current_depth != saved_depth + 1:
            return jsonify(error="The stage changed. Reload the topic before generating another stage."), 409

    try:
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

    add_post_to_queue(event, content, author)

    return jsonify({"message": "Post added successfully!"})


@app.route('/api/delete_post', methods=['POST'])
@with_selected_event
def delete_post(event):
    hash_id = request.json.get('hash_id')
    if not isinstance(hash_id, str) or not hash_id:
        return jsonify(error="Choose a post to delete."), 400
    event_id = md5_hash(event)
    tweets_file = f'Output/Tweets/tweets_{event_id}.json'
    queue_file = f'Output/GlobalContext/global_queue_{event_id}.json'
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
