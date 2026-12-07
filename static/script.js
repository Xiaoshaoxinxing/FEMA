'use strict';

const $ = (selector) => document.querySelector(selector);
const initial = JSON.parse($('#feed-data').textContent);
const featured = 'Which tastes better: sweet zongzi or savory zongzi?';
const suggestions = [
    [
        'Can the recognition of pineapple pizza be used to determine whether a person is truly Italian?',
        'The pineapple pizza debate',
        'Food & culture',
        'cup-hot',
        'food',
    ],
    [
        'The Cleveland Cavaliers won the 2016 NBA Finals, defeating the Golden State Warriors 4-3.',
        'Revisiting the 2016 NBA Finals',
        'Sports',
        'dribbble',
        'sports',
    ],
    [
        'A new trending topic has emerged: Can AI completely replace humans?',
        'Can AI replace humans?',
        'Technology',
        'cpu',
        'tech',
    ],
    [featured, 'Sweet or savory zongzi?', 'Food & culture', 'cup-hot', 'food'],
];
const state = { ...initial, stage: initial.max_depth, query: '', sort: 'original' };
const isStatic = initial.mode === 'static';
const isExperiment = initial.mode === 'experiment';
const assetsBase = new URL(initial.assets, location.href);
const topicsById = new Map(Object.entries(initial.topic_ids).map(([event, id]) => [id, event]));
const postIndex = new Map();
let authorFilter;
let focusedId = null;
let topicRequest = 0;
let generatingStage = null;
let generationMessage = '';
const expanded = new Set();
const dialog = $('#dialog');
const storageKey = 'fema.social.saved.v1' + (initial.experiment ? '.' + initial.experiment : '');
let saved = [];
try {
    const stored = JSON.parse(localStorage.getItem(storageKey) || '[]');
    if (Array.isArray(stored)) saved = stored.filter((item) => item && typeof item.id === 'string');
} catch {
    /* A disabled local store still allows browsing. */
}
let busy = false;
let noticeTimer;
const dateFormat = new Intl.DateTimeFormat('en', { month: 'short', day: 'numeric', timeZone: 'UTC' });
const cleanName = (name) => (name || 'Unnamed agent').replaceAll('_', ' ');
const indexOfEvent = () => (state.event == null ? -1 : state.events.indexOf(state.event));
const profile = (name) => state.agents.find((agent) => agent.name === name);
const quantity = (count, word) =>
    count + ' ' + (count === 1 ? word : word === 'reply' ? 'replies' : word + 's');

function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = text;
    return node;
}
function icon(name) {
    const node = el('span', 'icon i-' + name);
    node.setAttribute('aria-hidden', 'true');
    return node;
}
function button(label, glyph, action, className = 'soft-button', iconOnly = false) {
    const node = el('button', className);
    node.type = 'button';
    if (glyph) node.append(icon(glyph));
    if (iconOnly) {
        node.setAttribute('aria-label', label);
        node.title = label;
    } else node.append(el('span', '', label));
    node.addEventListener('click', action);
    return node;
}
function avatar(name, agent = profile(name)) {
    if (agent?.portrait) {
        const image = el('img', 'avatar');
        image.src = new URL('media/avatars/' + agent.portrait + '.webp', assetsBase);
        image.alt = '';
        return image;
    }
    const parts = cleanName(name).split(/[\s-]+/);
    const initials = (parts[0][0] || '?') + (parts.length > 1 ? parts.at(-1)[0] : '');
    const node = el('span', 'avatar', initials.toUpperCase());
    const hue = Array.from(name || '').reduce(
        (value, char) => (31 * value + char.codePointAt(0)) % 360,
        0
    );
    node.style.backgroundColor = 'hsl(' + hue + ' 35% 90%)';
    node.style.color = 'hsl(' + hue + ' 30% 30%)';
    node.setAttribute('aria-hidden', 'true');
    return node;
}
function richText(content) {
    const fragment = document.createDocumentFragment(), text = String(content || '');
    function appendText(part) {
        for (const token of part.split(/([#@][\p{L}\p{N}_]+)/gu)) {
            fragment.append(/^[#@][\p{L}\p{N}_]+$/u.test(token) ?
                el('span', 'tag', token) : document.createTextNode(token));
        }
    }
    let start = 0;
    if (state.query) {
        const escaped = state.query.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
        for (const match of text.matchAll(new RegExp(escaped, 'giu'))) {
            appendText(text.slice(start, match.index));
            fragment.append(el('mark', '', match[0]));
            start = match.index + match[0].length;
        }
    }
    appendText(text.slice(start));
    return fragment;
}
function timeLabel(value) {
    const node = el('time');
    const match = /^(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2})/.exec(value || '');
    if (!match) {
        node.textContent = value || '';
        return node;
    }
    node.dateTime = match[1] + 'T' + match[2];
    const day = new Date(match[1] + 'T00:00:00Z');
    node.textContent = Number.isNaN(day.getTime()) ? value : dateFormat.format(day) + ' · ' + match[2];
    node.title = 'Simulation time · ' + value;
    return node;
}
function notice(message) {
    clearTimeout(noticeTimer);
    $('#notice').textContent = message;
    $('#notice').hidden = false;
    noticeTimer = setTimeout(() => {
        $('#notice').hidden = true;
    }, 4000);
}
function showDialog(title, ...contents) {
    $('#dialog-title').textContent = title;
    $('#dialog-body').replaceChildren(...contents);
    dialog.setAttribute('aria-labelledby', 'dialog-title');
    if (!dialog.open) dialog.showModal();
    dialog.scrollTop = 0;
}
function closeDialog() {
    if (dialog.open) dialog.close();
}
function empty(text) {
    return el('p', 'empty', text);
}
function field(label, value = '', multi = false, required = false) {
    const wrap = el('label', 'field', label);
    const input = el(multi ? 'textarea' : 'input');
    input.value = value || '';
    input.required = required;
    if (multi) input.rows = 3;
    wrap.append(input);
    return { wrap, input };
}
function submit(label) {
    const node = el('button', 'primary', label);
    node.type = 'submit';
    return node;
}
async function api(path, data) {
    const url = new URL(path.slice(1), new URL('../', assetsBase));
    if (isExperiment) url.searchParams.set('experiment', initial.experiment);
    const response = await fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data),
    });
    if (!response.ok) {
        const detail = await response.json().catch(() => ({}));
        throw Error(
            detail.error || 'Could not complete the request. Check the local server and try again.'
        );
    }
    return response.json();
}
async function working(task) {
    if (busy) return;
    busy = true;
    document.body.classList.add('busy');
    document.body.setAttribute('aria-busy', 'true');
    try {
        await task();
    } catch (error) {
        if (dialog.open) {
            let msg = $('#dialog-body .form-error');
            if (!msg) {
                msg = el('p', 'form-error');
                msg.setAttribute('role', 'alert');
                $('#dialog-body').append(msg);
            }
            msg.textContent = error.message;
        } else notice(error.message);
    } finally {
        busy = false;
        document.body.classList.remove('busy');
        document.body.removeAttribute('aria-busy');
    }
}
function endpoint(route) {
    if (!isExperiment || indexOfEvent() < 0) throw Error('Open a local experiment to edit this topic.');
    return '/api/' + route + '?event=' + encodeURIComponent(state.event);
}
async function topicData(event) {
    if (!isStatic) return api('/api/event_data?view=feed', { event });
    const response = await fetch(new URL('data/' + initial.topic_ids[event] + '.json', location.href));
    if (!response.ok) throw Error('Could not load this discussion. Please try again.');
    return response.json();
}
function indexPosts() {
    postIndex.clear();
    function visit(post, root) {
        postIndex.set(post.hash_id, { post, root });
        for (const reply of post.comments || []) visit(reply, root);
    }
    for (const post of state.tweets) visit(post, post.hash_id);
}
function clearFilters() {
    state.query = '';
    authorFilter = undefined;
    $('#feed-search').value = '';
}
function readingUrl(postId = null) {
    const url = new URL(initial.home, location.href);
    const topicId = initial.topic_ids[state.event];
    if (topicId) {
        url.searchParams.set('topic', topicId);
        url.searchParams.set('stage', state.stage);
        if (postId) url.hash = 'post-' + postId;
    }
    return url;
}
function writeAddress(method) {
    if (indexOfEvent() < 0) return;
    const url = readingUrl(focusedId);
    if (url.href !== location.href) history[method + 'State'](null, '', url);
}
function focusPost(id) {
    const node = document.getElementById('post-' + id);
    if (node) {
        node.scrollIntoView({ block: 'start' });
        node.focus({ preventScroll: true });
    }
}
async function navigate(event, { stage = null, postId = null, historyMode = 'push', scroll = true } = {}) {
    const request = ++topicRequest;
    if (event !== state.event) {
        const data = await topicData(event);
        if (request !== topicRequest) return;
        Object.assign(state, data, { event });
        indexPosts();
    }
    clearFilters();
    expanded.clear();
    state.sort = 'original';
    $('#sort-order').value = state.sort;
    state.stage = stage === null ? state.max_depth : Math.min(Math.max(stage, 0), state.max_depth);
    const entry = postIndex.get(postId);
    focusedId = entry ? postId : null;
    if (entry) {
        state.stage = Math.max(entry.post.depth, state.stage);
        expanded.add(entry.root);
    }
    closeDialog();
    render();
    writeAddress(historyMode);
    if (entry) focusPost(postId);
    else if (scroll) window.scrollTo(0, 0);
    if (postId && !entry) notice('This post is no longer in this discussion.');
}
async function restoreLocation() {
    const url = new URL(location.href);
    const topicId = url.searchParams.get('topic');
    const event = topicsById.get(topicId) || initial.event;
    const value = url.searchParams.get('stage');
    const stage = value !== null && /^\d+$/.test(value) ? Number(value) : null;
    const postId = url.hash.startsWith('#post-') ? url.hash.slice(6) : null;
    try {
        await navigate(event, { stage, postId, historyMode: 'replace', scroll: false });
        if (topicId && !topicsById.has(topicId)) notice('This topic is no longer in the archive.');
    } catch (error) {
        render();
        notice(error.message);
    }
}
function switchTopic(event) {
    return working(() => navigate(event));
}
async function copyLink(postId = null) {
    const url = readingUrl(postId).href;
    try {
        await navigator.clipboard.writeText(url);
        notice('Link copied.');
    } catch {
        const link = field('Copy this link', url);
        link.input.readOnly = true;
        showDialog('Share this discussion', link.wrap);
        link.input.focus();
        link.input.select();
    }
}
async function mutate(route, data) {
    await api(endpoint(route), data);
    await reloadTopic();
}
async function reloadTopic(latest = false) {
    const data = await topicData(state.event);
    Object.assign(state, data);
    state.stage = latest ? state.max_depth : Math.min(state.stage, state.max_depth);
    if (latest) focusedId = null;
    indexPosts();
    if (!postIndex.has(focusedId)) focusedId = null;
    render();
    writeAddress('replace');
}
function setStage(value) {
    if (busy) return;
    state.stage = Math.min(state.max_depth, Math.max(0, value));
    focusedId = null;
    render();
    writeAddress('replace');
}
function stageWidget() {
    const wrap = el('div', 'stage-widget');
    const row = el('div', 'stage-row');
    row.append(el('strong'), el('span'));
    const track = el('div', 'stage-track');
    const range = el('input');
    range.type = 'range';
    range.min = 0;
    range.setAttribute('aria-label', 'Replay stage');
    range.addEventListener('change', () => setStage(Number(range.value)));
    const minus = button('Previous stage', 'dash-lg', () => setStage(state.stage - 1), 'step', true);
    const plus = button('Next stage', 'plus-lg', () => setStage(state.stage + 1), 'step', true);
    track.append(minus, range, plus);
    wrap.append(row, track);
    return wrap;
}
function stageControls() {
    $('#current-stage').textContent = 'Stage ' + state.stage;
    if (!$('#replay-desktop .stage-widget')) $('#replay-desktop').append(stageWidget());
    for (const widget of document.querySelectorAll('.stage-widget')) {
        widget.querySelector('.stage-row strong').textContent = 'Stage ' + state.stage;
        widget.querySelector('.stage-row span').textContent = state.max_depth + ' recorded';
        const range = widget.querySelector('input');
        range.max = state.max_depth;
        range.value = state.stage;
        range.setAttribute('aria-valuetext', 'Stage ' + state.stage + ' of ' + state.max_depth);
        widget.querySelector('.step:first-child').disabled = state.stage === 0;
        widget.querySelector('.step:last-child').disabled = state.stage === state.max_depth;
    }
}
function stageDialog() {
    const items = [stageWidget()];
    if (isStatic) {
        const local = el('a', 'text-link', 'Run a local experiment');
        local.href = 'https://github.com/Xiaoshaoxinxing/FEMA#explore-a-saved-conversation';
        items.push(local);
    }
    showDialog('Stage replay', ...items);
    stageControls();
}

function searchBranch(post) {
    const children = post.comments.map(searchBranch).filter(Boolean);
    const matches = post.depth <= state.stage && (authorFilter === undefined || post.author === authorFilter) &&
        [post.author, cleanName(post.author), post.content].some(v =>
            String(v || '').toLowerCase().includes(state.query));
    return matches || children.length ? { ...post, comments: children } : null;
}
function jumpTo(id) {
    const entry = postIndex.get(id);
    if (!entry) return;
    clearFilters();
    state.stage = Math.max(entry.post.depth, state.stage);
    focusedId = id;
    expanded.add(entry.root);
    closeDialog();
    render();
    writeAddress('push');
    focusPost(id);
}
function stageSummary() {
    const summary = $('#stage-summary');
    summary.replaceChildren();
    const additions = Array.from(postIndex.values(), entry => entry.post)
        .filter(p => p.depth === state.stage)
        .sort((a, b) => String(a.tweet_time).localeCompare(String(b.tweet_time)));
    const change = additions.length === 0 ? 'No new posts or replies' :
        quantity(additions.length, 'new message');
    summary.append(el('span', '', change + ' in stage ' + state.stage));
    if (additions.length)
        summary.append(button('Jump to first', 'arrow-right', () => jumpTo(additions[0].hash_id), 'text-link'));
    if (authorFilter !== undefined) {
        summary.append(button('Posts by ' + cleanName(authorFilter), 'x-lg', () => {
            authorFilter = undefined;
            render();
        }, 'soft-button'));
    }
    if (isExperiment) {
        const next = state.max_depth + 1;
        if (generatingStage === null)
            summary.append(button('Generate stage ' + next, 'plus-lg', () => confirmGeneration(next), 'text-link'));
        if (generationMessage) {
            const status = el('span', 'generation-status', generationMessage);
            status.setAttribute('role', 'status');
            summary.append(status);
        }
    }
}
function confirmGeneration(next) {
    const actions = el('div', 'form-actions');
    actions.append(button('Cancel', '', closeDialog), button('Generate stage ' + next, 'arrow-right', async () => {
        if (generatingStage !== null) return;
        generatingStage = next;
        generationMessage = 'Generating stage ' + next + '…';
        closeDialog();
        render();
        try {
            await api(endpoint('simulate'), { depth: next, previous_depth: next - 1 });
            await reloadTopic(true);
            generationMessage = 'Stage ' + next + ' saved.';
        } catch (error) {
            generationMessage = error.message;
        } finally {
            generatingStage = null;
            render();
        }
    }, 'primary'));
    showDialog('Generate stage ' + next + '?', el('p', 'subtle',
        'This calls your configured chat model and saves the next stage in this local experiment.'), actions);
}
function countReplies(post) {
    return post.comments.reduce((sum, child) => sum + Number(child.depth <= state.stage) + countReplies(child), 0);
}
function savedIndex(post) {
    return saved.findIndex((item) => item.topic === state.event && item.id === post.hash_id);
}
function saveList(next) {
    try {
        localStorage.setItem(storageKey, JSON.stringify(next));
        saved = next;
        return true;
    } catch {
        notice('This browser could not save the bookmark.');
        return false;
    }
}
function bookmark(post, control) {
    const index = savedIndex(post);
    const next =
        index < 0
            ? [
                  ...saved,
                  { topic: state.event, id: post.hash_id, stage: state.stage, author: post.author, content: post.content },
              ]
            : saved.filter((_, i) => i !== index);
    if (saveList(next)) {
        setBookmarkState(control, index < 0);
        notice(index < 0 ? 'Post saved on this device.' : 'Bookmark removed.');
    }
}
function setBookmarkState(node, marked) {
    const label = marked ? 'Remove bookmark' : 'Save post';
    node.title = label;
    node.setAttribute('aria-label', label);
    node.setAttribute('aria-pressed', String(marked));
    node.replaceChildren(icon(marked ? 'bookmark-fill' : 'bookmark'));
}
function bookmarkButton(post) {
    const node = el('button', 'action bookmark');
    node.type = 'button';
    node.addEventListener('click', () => bookmark(post, node));
    setBookmarkState(node, savedIndex(post) >= 0);
    return node;
}
function shareButton(post) {
    return button('Copy link to ' + cleanName(post.author) + '’s ' + (post.reply_to_hash_id ? 'reply' : 'post'),
        'link-45deg', () => copyLink(post.hash_id), 'action copy-link', true);
}
function identifyPost(node, post) {
    node.dataset.id = post.hash_id;
    node.id = 'post-' + post.hash_id;
    node.tabIndex = -1;
    node.classList.toggle('linked-post', focusedId === post.hash_id);
}
function authorNode(name, compact = false) {
    const agent = profile(name);
    const node = el(agent ? 'button' : 'div', compact ? 'thread-head' : 'author');
    if (agent) {
        node.type = 'button';
        node.addEventListener('click', () => profileDialog(agent));
    }
    const info = el('span');
    const label = el('strong');
    label.append(richText(cleanName(name)));
    info.append(label);
    if (!compact && agent?.occupation) info.append(el('small', '', agent.occupation));
    node.append(avatar(name), info);
    return node;
}
function laterParentLink(post) {
    const kind = post.reply_to_hash_id ? 'reply' : 'post';
    return button('View parent ' + kind + ' in stage ' + post.depth, 'layers',
        () => jumpTo(post.hash_id), 'soft-button');
}
function threadNode(replies) {
    const thread = el('div', 'thread');
    thread.append(...replies.map(reply => replyNode(reply, 0)));
    return thread;
}
function replyNode(reply, level) {
    const node = el('div', 'reply');
    if (reply.depth > state.stage) {
        node.append(laterParentLink(reply));
    } else {
        identifyPost(node, reply);
        const head = el('div', 'thread-head');
        head.append(authorNode(reply.author, true), timeLabel(reply.tweet_time));
        if (indexOfEvent() >= 0) head.append(shareButton(reply), bookmarkButton(reply));
        const content = el('p');
        content.append(richText(reply.content));
        node.append(head, content);
    }
    for (const child of reply.comments) {
        const nested = replyNode(child, level + 1);
        if (level >= 2) nested.style.marginLeft = '-8px';
        node.append(nested);
    }
    return node;
}
function postNode(post, fullThread) {
    const card = el('article', 'post');
    if (post.depth > state.stage) {
        card.append(laterParentLink(post), threadNode(post.comments));
        return card;
    }
    identifyPost(card, post);
    const byline = el('div', 'post-byline');
    const meta = el('div', 'post-time');
    meta.append(timeLabel(post.tweet_time));
    if (isExperiment && generatingStage === null)
        meta.append(
            button(
                'Post options for ' + cleanName(post.author),
                'three-dots',
                () => postMenu(post),
                'icon-btn',
                true
            )
        );
    byline.append(authorNode(post.author), meta);
    const body = el('p', 'post-body');
    body.append(richText(post.content));
    const actions = el('div', 'post-actions');
    const count = countReplies(fullThread);
    const searching = Boolean(state.query) || authorFilter !== undefined;
    const open = expanded.has(post.hash_id) || searching;
    const replies = button(
        quantity(count, 'reply') + (searching && count ? ' · View full thread' : ''),
        'chat',
        () => {
            if (searching) {
                jumpTo(post.hash_id);
                return;
            }
            if (expanded.has(post.hash_id)) expanded.delete(post.hash_id);
            else expanded.add(post.hash_id);
            renderPosts();
            Array.from(document.querySelectorAll('.post'))
                .find((n) => n.dataset.id === post.hash_id)
                ?.querySelector('.replies')
                ?.focus({ preventScroll: true });
        },
        'action replies'
    );
    replies.disabled = !count;
    replies.setAttribute('aria-expanded', String(Boolean(post.comments.length && open)));
    const likes = post.likes || [];
    const likeButton = button(
        String(likes.length),
        'heart',
        () => showDialog('Liked by', ...likes.map((name) => authorNode(name))),
        'action'
    );
    likeButton.setAttribute('aria-label', quantity(likes.length, 'like') + '. Show people');
    likeButton.disabled = !likes.length;
    actions.append(replies, likeButton);
    if (indexOfEvent() >= 0) {
        actions.append(bookmarkButton(post), shareButton(post));
    }
    card.append(byline, body, actions);
    if (post.comments.length && open) card.append(threadNode(post.comments));
    return card;
}
function renderPosts() {
    const posts = state.tweets.map(visibleAtStage).filter(Boolean);
    if (state.sort === 'latest') {
        // Posts published in the same simulation minute are newest in reverse insertion order.
        posts.reverse().sort((a, b) => String(b.tweet_time).localeCompare(String(a.tweet_time)));
    }
    if (state.sort === 'likes') posts.sort((a, b) => (b.likes?.length || 0) - (a.likes?.length || 0));
    const cards = [];
    const filtering = state.query || authorFilter !== undefined;
    for (const post of posts) {
        const filtered = filtering ? searchBranch(post) : post;
        if (filtered) cards.push(postNode(filtered, post));
    }
    $('#tweets-container').replaceChildren(...(cards.length ? cards :
        [empty(filtering ? 'No posts or replies match at this stage.' : 'No posts at this stage.')]));
}
function personRow(agent) {
    const node = el('button', 'person');
    node.type = 'button';
    node.addEventListener('click', () => profileDialog(agent));
    const info = el('span', 'person-copy');
    info.append(el('strong', '', cleanName(agent.name)), el('small', '', agent.occupation));
    const main = el('span', 'person-main');
    main.append(avatar(agent.name, agent), info);
    const dot = el('span', 'presence' + (agent.online ? ' online' : ''));
    dot.title = agent.online ? 'Online' : 'Offline';
    dot.setAttribute('aria-label', dot.title);
    node.append(main, dot);
    return node;
}
function render() {
    const special = state.event === featured;
    $('#topic-cover').classList.toggle('featured', special);
    const title = $('#topic-title');
    if (special)
        title.replaceChildren(document.createTextNode('Sweet or savory'), el('em', '', 'zongzi?'));
    else
        title.textContent =
            state.event || (state.tweets.length ? 'Archived conversation' : 'Community conversations');
    const meta = $('#topic-meta');
    meta.replaceChildren();
    const stack = el('span', 'avatar-stack');
    for (const agent of state.agents.slice(0, 3)) stack.append(avatar(agent.name, agent));
    const entries = Array.from(postIndex.values()).filter(({ post }) => post.depth <= state.stage).length;
    meta.append(
        stack,
        el('span', '', quantity(state.agents.length, 'agent')),
        el('span', 'meta-dot', '·'),
        el('span', '', entries + ' posts & replies')
    );
    $('#agent-count').textContent = String(state.agents.length);
    $('#people').replaceChildren(...state.agents.slice(0, 6).map(personRow));
    const items = suggestions
        .filter(([event]) => event !== state.event && state.events.includes(event))
        .slice(0, 3);
    if (!items.length)
        for (const event of state.events.filter((t) => t !== state.event).slice(0, 3))
            items.push([event, event, 'Discussion', 'hash', '']);
    $('#discover').replaceChildren(
        ...items.map(([event, title, category, glyph, style]) => {
            const node = el('button', 'topic-row');
            node.type = 'button';
            node.addEventListener('click', () => switchTopic(event));
            const tile = el('span', 'topic-tile ' + style);
            tile.append(icon(glyph));
            const info = el('span');
            info.append(el('strong', '', title), el('small', '', category));
            node.append(tile, info);
            return node;
        })
    );
    const primary = document.querySelector('.top-actions .primary');
    primary.disabled = (indexOfEvent() < 0 && initial.mode !== 'archive') || generatingStage !== null;
    stageControls();
    stageSummary();
    renderPosts();
}
function visibleAtStage(post) {
    // Some archived replies were recorded at an earlier stage than their parent.
    const comments = (post.comments || []).map(visibleAtStage).filter(Boolean);
    if (post.depth > state.stage && !comments.length) return null;
    return { ...post, comments };
}

function postMenu(post) {
    const remove = button(
        'Delete post',
        'trash3',
        () => {
            const actions = el('div', 'form-actions');
            actions.append(
                button('Cancel', '', closeDialog),
                button(
                    'Delete post',
                    'trash3',
                    () =>
                        working(async () => {
                            await mutate('delete_post', { hash_id: post.hash_id });
                            closeDialog();
                            notice('Post deleted.');
                        }),
                    'primary'
                )
            );
            showDialog(
                'Delete this post?',
                el('p', 'subtle', 'This permanently deletes the post and all its replies from this topic.'),
                actions
            );
        },
        'menu-row'
    );
    showDialog('Post options', remove);
}
function compose() {
    if (!isExperiment || generatingStage !== null) return;
    const form = el('form', 'form');
    const name = field('Display name', '', false, true),
        content = field('Post', '', true, true);
    content.input.placeholder = 'Share your perspective…';
    const actions = el('div', 'form-actions');
    actions.append(submit('Publish post'));
    form.append(el('p', 'subtle', state.event), name.wrap, content.wrap, actions);
    form.addEventListener('submit', (e) => {
        e.preventDefault();
        working(async () => {
            const author = name.input.value.trim(),
                text = content.input.value.trim();
            if (!author || !text) throw Error('Enter a display name and a post.');
            await mutate('add_post_to_queue', { author, content: text });
            state.sort = 'latest';
            $('#sort-order').value = 'latest';
            state.stage = state.max_depth;
            clearFilters();
            focusedId = null;
            writeAddress('replace');
            render();
            closeDialog();
            notice('Your post is in the discussion.');
        });
    });
    showDialog('New post', form);
}
function topicsDialog() {
    const search = el('input', 'dialog-search');
    search.type = 'search';
    search.placeholder = 'Find a topic…';
    search.setAttribute('aria-label', 'Find a topic');
    const list = el('div', 'dialog-group');
    function draw() {
        const query = search.value.trim().toLowerCase();
        const rows = state.events.flatMap((event, index) => {
            if (!event.toLowerCase().includes(query)) return [];
            const row = el('div', 'dialog-row' + (event === state.event ? ' current' : ''));
            const pick = el('button');
            pick.type = 'button';
            pick.append(el('small', '', 'Topic ' + (index + 1)), el('strong', '', event));
            pick.addEventListener('click', () => switchTopic(event));
            row.append(pick);
            return [row];
        });
        list.replaceChildren(...(rows.length ? rows : [empty('No matching topics.')]));
    }
    search.addEventListener('input', draw);
    draw();
    const items = [search, list];
    if (!isStatic) {
        items.push(button('New topic', 'plus-lg', newTopic, 'soft-button'));
        if (initial.experiments.length) {
            items.push(el('h3', 'profile-field', 'Local experiments'));
            for (const experiment of initial.experiments) {
                const link = el('a', 'experiment-link');
                link.href = experiment.url;
                link.append(el('strong', '', experiment.event), el('small', '',
                    new Date(experiment.created).toLocaleString()));
                items.push(link);
            }
        }
        if (isExperiment) {
            const archive = el('a', 'text-link', 'Explore the original archive');
            archive.href = new URL('../', assetsBase);
            items.push(archive);
        }
    }
    showDialog('Explore topics', ...items);
}
function startExperiment() {
    if (!state.event) { newTopic(); return; }
    const actions = el('div', 'form-actions');
    actions.append(button('Cancel', '', closeDialog), button('Create local copy', 'plus-lg', () =>
        working(async () => {
            const result = await api('/api/experiments', { event: state.event });
            location.assign(result.url);
        }), 'primary'));
    showDialog('Start an experiment', el('p', 'subtle',
        'Copy the saved checkpoint at stage ' + state.max_depth + ' to edit agents, publish posts, or generate the next stage.'),
        actions);
}
function newTopic() {
    const form = el('form', 'form'),
        topic = field('Discussion topic', '', false, true);
    form.append(topic.wrap, submit('Create topic'));
    form.addEventListener('submit', (e) => {
        e.preventDefault();
        working(async () => {
            const value = topic.input.value.trim();
            if (!value) throw Error('Enter a discussion topic.');
            const result = await api('/api/experiments', { event: value, fresh: true });
            location.assign(result.url);
        });
    });
    showDialog('New topic', form);
}
function agentsDialog() {
    const list = el('div', 'dialog-group');
    list.append(
        ...(state.agents.length ? state.agents.map(personRow) : [empty('No agents in this discussion.')])
    );
    const contents = [list];
    if (isExperiment && generatingStage === null)
        contents.push(button('New agent', 'plus-lg', () => agentForm(), 'soft-button'));
    showDialog('Agent directory', ...contents);
}
function profileDialog(agent) {
    const head = el('div', 'profile-heading');
    const label = el('div');
    label.append(el('strong', '', cleanName(agent.name)), el('p', 'subtle', agent.occupation));
    head.append(avatar(agent.name, agent), label);
    const details = [head];
    for (const [key, title] of [
        ['character', 'Personality'],
        ['experience', 'Background'],
        ['interest', 'Interests'],
    ]) {
        if (!agent[key]) continue;
        const section = el('div', 'profile-field');
        section.append(el('h3', '', title), el('p', '', agent[key]));
        details.push(section);
    }
    details.push(button('View contributions in this topic', 'chat', () => {
        clearFilters();
        authorFilter = agent.name;
        closeDialog();
        render();
        $('#stage-summary').scrollIntoView({ block: 'start' });
    }, 'soft-button'));
    if (isExperiment && generatingStage === null) {
        const actions = el('div', 'form-actions');
        actions.append(
            button(agent.online ? 'Set offline' : 'Set online', 'activity', () =>
                working(async () => {
                    await mutate('toggle_online_agent', { name: agent.name, online: !agent.online });
                    profileDialog(profile(agent.name));
                })
            ),
            button('Edit profile', 'pencil', () => agentForm(agent), 'primary')
        );
        details.push(actions);
    }
    showDialog('Agent profile', ...details);
}
function agentForm(agent) {
    const form = el('form', 'form');
    const fields = {};
    for (const [key, label] of [
        ['name', 'Name'],
        ['occupation', 'Occupation'],
        ['character', 'Personality'],
        ['experience', 'Background'],
        ['interest', 'Interests'],
    ]) {
        fields[key] = field(
            label,
            agent?.[key],
            !['name', 'occupation'].includes(key),
            key === 'name' && !agent
        );
        if (agent && key === 'name') fields[key].input.disabled = true;
        form.append(fields[key].wrap);
    }
    const actions = el('div', 'form-actions');
    if (agent)
        actions.append(button('Delete agent', 'trash3', () => confirmDeleteAgent(agent), 'danger'));
    actions.append(submit(agent ? 'Save changes' : 'Add agent'));
    form.append(actions);
    form.addEventListener('submit', (e) => {
        e.preventDefault();
        working(async () => {
            const data = Object.fromEntries(
                Object.entries(fields).map(([k, v]) => [k, v.input.value.trim()])
            );
            if (agent) data.name = agent.name;
            else if (!data.name || profile(data.name))
                throw Error('Choose a unique name for this agent.');
            await mutate(agent ? 'update_agent' : 'add_agent', data);
            profileDialog(profile(data.name));
        });
    });
    showDialog(agent ? 'Edit profile' : 'New agent', form);
}
function confirmDeleteAgent(agent) {
    const actions = el('div', 'form-actions');
    actions.append(
        button('Cancel', '', () => profileDialog(agent)),
        button(
            'Delete agent',
            'trash3',
            () =>
                working(async () => {
                    await mutate('delete_agent', { name: agent.name });
                    agentsDialog();
                }),
            'primary'
        )
    );
    showDialog(
        'Delete agent?',
        el('p', 'subtle', cleanName(agent.name) + ' will be removed from this topic.'),
        actions
    );
}
function savedDialog() {
    const list = el('div', 'dialog-group');
    if (!saved.length) list.append(empty('Bookmark a post to find it here on this device.'));
    for (const item of [...saved].reverse()) {
        const row = el('div', 'dialog-row'),
            pick = el('button');
        pick.type = 'button';
        pick.append(
            el('small', '', cleanName(item.author)),
            el('strong', '', item.content?.slice(0, 100))
        );
        pick.addEventListener('click', () =>
            working(async () => {
                if (!state.events.includes(item.topic))
                    throw Error('This topic is no longer in the list.');
                await navigate(item.topic, { stage: item.stage ?? null, postId: item.id });
            })
        );
        row.append(
            pick,
            button(
                'Remove saved post',
                'x-lg',
                () => {
                    if (saveList(saved.filter((s) => s !== item))) {
                        renderPosts();
                        savedDialog();
                    }
                },
                'icon-btn',
                true
            )
        );
        list.append(row);
    }
    showDialog('Saved posts', list);
}
const actions = {
    feed: () => {
        closeDialog();
        window.scrollTo(0, 0);
    },
    topics: topicsDialog,
    agents: agentsDialog,
    saved: savedDialog,
    compose,
    share: () => copyLink(),
    experiment: startExperiment,
    replay: stageDialog,
    close: closeDialog,
};
document.addEventListener('click', (e) => {
    const trigger = e.target.closest('[data-action]');
    if (trigger && !busy) actions[trigger.dataset.action]?.();
});
dialog.addEventListener('click', (e) => {
    const rect = dialog.getBoundingClientRect();
    if (
        e.target === dialog &&
        !busy &&
        (e.clientX < rect.left ||
            e.clientX > rect.right ||
            e.clientY < rect.top ||
            e.clientY > rect.bottom)
    )
        closeDialog();
});
dialog.addEventListener('cancel', (e) => {
    if (busy) e.preventDefault();
});
$('#feed-search').addEventListener('input', (e) => {
    state.query = e.target.value.trim().toLowerCase();
    renderPosts();
});
$('#sort-order').addEventListener('change', (e) => {
    state.sort = e.target.value;
    renderPosts();
});
document.addEventListener('keydown', (e) => {
    if (
        e.key === '/' &&
        !dialog.open &&
        !e.ctrlKey &&
        !e.metaKey &&
        !e.altKey &&
        !['INPUT', 'TEXTAREA', 'SELECT'].includes(e.target.tagName)
    ) {
        e.preventDefault();
        $('#feed-search').focus();
    }
});
indexPosts();
window.addEventListener('popstate', restoreLocation);
restoreLocation();
