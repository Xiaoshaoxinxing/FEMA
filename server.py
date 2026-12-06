import json
import os
from pathlib import Path

from flask import Flask, request, render_template, jsonify

from llm_base import SimulationSetupError
from main import add_post_to_queue, create_data, initial_agent_record, md5_hash, process

app = Flask(__name__)


def load_tweets(filename):
    if os.path.exists(filename):
        with open(filename, 'r', encoding='utf-8') as f:
            return preprocess_tweets(json.load(f))
    return [], 0


def load_tweets_with_comments(filename):
    if os.path.exists(filename):
        with open(filename, 'r', encoding='utf-8') as f:
            return preprocess_tweets(json.load(f), True)
    return [], 0


def load_events(filename):
    if os.path.exists(filename):
        with open(filename, 'r', encoding='utf-8') as f:
            return [line.strip() for line in f]
    return []


def save_events(filename, events):
    with open(filename, 'w', encoding='utf-8') as f:
        for event in events:
            f.write(event + '\n')


def load_agents(filename):
    if os.path.exists(filename):
        with open(filename, 'r', encoding='utf-8') as f:
            return json.load(f)
    return []


def save_agents(filename, agents):
    with open(filename, 'w', encoding='utf-8') as f:
        json.dump(agents, f, ensure_ascii=False, indent=4)


def preprocess_tweets(tweets, individual_comment=False):
    tweet_dict = {}
    root_tweets = []
    max_depth = 0

    for tweet in tweets:
        tweet['comments'] = []
        tweet_dict[tweet['hash_id']] = tweet
        if tweet['depth'] > max_depth:
            max_depth = tweet['depth']

    for tweet in tweets:
        if not individual_comment:
            if tweet['reply_to_hash_id'] is None:
                root_tweets.append(tweet)
            else:
                parent_tweet = tweet_dict.get(tweet['reply_to_hash_id'])
                if parent_tweet:
                    parent_tweet['comments'].append(tweet)
                else:
                    print(f"Warning: Parent tweet with hash_id {tweet['reply_to_hash_id']} not found.")
        else:
            root_tweets.append(tweet)
            if tweet['reply_to_hash_id'] is not None:
                parent_tweet = tweet_dict.get(tweet['reply_to_hash_id'])
                if parent_tweet:
                    parent_tweet['comments'].append(tweet)
                else:
                    print(f"Warning: Parent tweet with hash_id {tweet['reply_to_hash_id']} not found.")

    for tweet in root_tweets:
        tweet['total_comments'] = count_comments(tweet)

    return root_tweets, max_depth


def count_comments(tweet):
    total = len(tweet['comments'])
    for comment in tweet['comments']:
        total += count_comments(comment)
    return total


project_tweets_file = 'Output/Tweets/tweets_4dd1419ab4d3b7ffa58d346f2967fdad.json'
project_events_file = 'Output/events.txt'
project_agents_file = 'Output/Agents/agents_4dd1419ab4d3b7ffa58d346f2967fdad.json'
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
    tweets, max_depth = load_tweets(f'Output/Tweets/tweets_{project_name}.json')
    agents = load_agents(f'Output/Agents/agents_{project_name}.json')
    return render_feed(events, event, tweets, agents, max_depth)


@app.route('/tweets', methods=['POST'])
def show_tweets():
    tweets_json = request.json
    tweets, max_depth = preprocess_tweets(tweets_json)
    events = load_events(project_events_file)
    agents = load_agents(project_agents_file)
    return render_feed(events, None, tweets, agents, max_depth)


@app.route('/api/tweets', methods=['GET'])
def get_tweets():
    tweets, max_depth = load_tweets(project_tweets_file)
    return jsonify(tweets)


@app.route('/api/events', methods=['POST'])
def save_events_api():
    events = request.json.get('events', [])
    save_events(project_events_file, events)
    return jsonify({"message": "Events saved successfully!"})


@app.route('/api/event_data', methods=['POST'])
def get_event_data():
    event = request.json.get('event', '')
    if isinstance(event, int):
        event = get_line_from_file('Output/events.txt', event)
    event_hash = md5_hash(event)
    print(f'hash:{event_hash}')
    tweets_file = f'Output/Tweets/tweets_{event_hash}.json'
    agents_file = f'Output/Agents/agents_{event_hash}.json'

    if not os.path.exists(tweets_file) or not os.path.exists(agents_file):
        create_data(event_hash)

    tweets, max_depth = load_tweets(tweets_file)
    agents = load_agents(agents_file)
    if request.args.get('view') == 'feed':
        agents = public_profiles(agents)
    return jsonify({"tweets": tweets, "agents": agents, "max_depth": max_depth})


def get_line_from_file(file_path, line_number):
    with open(file_path, 'r', encoding='utf-8') as file:
        for current_line_number, line in enumerate(file, start=1):
            if current_line_number == line_number:
                return line.strip()
    raise ValueError("Line number is out of range")


@app.route('/api/update_agent', methods=['POST'])
def update_agent():
    data = request.json
    project_name = request.args.get('project_name')

    content = md5_hash(get_line_from_file('Output/events.txt', int(project_name)))

    agents_file = f'Output/Agents/agents_{content}.json'

    agents = load_agents(agents_file)
    for agent in agents:
        if agent['name'] == data.get('name'):
            for field in ('occupation', 'experience', 'character', 'interest', 'online'):
                if field in data:
                    agent[field] = data[field]
            break
    else:
        return jsonify({"error": "Agent not found in this discussion."}), 404

    save_agents(agents_file, agents)
    return jsonify({"message": "Agent updated successfully!"})


@app.route('/api/delete_agent', methods=['POST'])
def delete_agent():
    data = request.json
    project_name = request.args.get('project_name')

    content = md5_hash(get_line_from_file('Output/events.txt', int(project_name)))

    agents_file = f'Output/Agents/agents_{content}.json'

    agents = load_agents(agents_file)
    agent_name = data.get('name')

    agents = [agent for agent in agents if agent['name'] != agent_name]

    save_agents(agents_file, agents)
    return jsonify({"message": "Agent deleted successfully!"})


@app.route('/api/add_agent', methods=['POST'])
def add_agent():
    data = request.json
    project_name = request.args.get('project_name')

    content = md5_hash(get_line_from_file('Output/events.txt', int(project_name)))

    agents_file = f'Output/Agents/agents_{content}.json'

    agents = load_agents(agents_file)
    if not data.get('name') or any(agent['name'] == data['name'] for agent in agents):
        return jsonify({"error": "Choose a unique name for this agent."}), 400
    agents.append(initial_agent_record(data, online=False))

    save_agents(agents_file, agents)
    return jsonify({"message": "Agent added successfully!"})


@app.route('/api/toggle_online_agent', methods=['POST'])
def toggle_online_agent():
    data = request.json
    project_name = request.args.get('project_name')

    content = md5_hash(get_line_from_file('Output/events.txt', int(project_name)))
    agents_file = f'Output/Agents/agents_{content}.json'

    agents = load_agents(agents_file)
    agent_name = data.get('name')
    online_status = data.get('online')

    for agent in agents:
        if agent['name'] == agent_name:
            agent['online'] = online_status
            break

    save_agents(agents_file, agents)
    return jsonify({"message": "Agent online status updated successfully!"})


@app.route('/api/simulate', methods=['POST'])
def simulate():
    data = request.json
    current_depth = data.get('depth')

    project_name = request.args.get('project_name')
    event_content = get_line_from_file('Output/events.txt', int(project_name))

    try:
        result = process(event_content, int(current_depth))
    except SimulationSetupError as exc:
        return jsonify({"error": str(exc)}), 503

    print(f'Simulation completed for event: {event_content} at depth: {current_depth}')

    return jsonify({"message": "Simulation completed!", "result": result})


@app.route('/api/add_post_to_queue', methods=['POST'])
def add_post():
    data = request.json
    project_name = request.args.get('project_name')
    author = data.get('author')
    content = data.get('content')

    event_name = get_line_from_file('Output/events.txt', int(project_name))

    # Call the method from main.py to add the post to the queue
    add_post_to_queue(event_name, content, author)

    return jsonify({"message": "Post added successfully!"})


@app.route('/api/delete_post', methods=['POST'])
def delete_post():
    data = request.json
    project_name = md5_hash(get_line_from_file('Output/events.txt', int(request.args.get('project_name'))))
    hash_id = data.get('hash_id')

    tweets_file = f'Output/Tweets/tweets_{project_name}.json'
    tweets, max_depth = load_tweets_with_comments(tweets_file)

    # Filter out the tweet with the matching hash_id
    updated_tweets = [tweet for tweet in tweets if tweet['hash_id'] != hash_id]

    # Save the updated tweets back to the JSON file
    with open(tweets_file, 'w', encoding='utf-8') as f:
        json.dump(updated_tweets, f, ensure_ascii=False, indent=4)

    return jsonify({"message": "Post deleted successfully!"})


if __name__ == '__main__':
    app.run(debug=False, port=7382)
