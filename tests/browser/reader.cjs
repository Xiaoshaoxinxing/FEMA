// Run against the static export, e.g. node tests/browser/reader.cjs http://localhost:8000/
const assert = require('node:assert/strict');
const { chromium } = require('playwright');

async function testReader(base) {
    const browser = await chromium.launch({ channel: process.env.PLAYWRIGHT_CHANNEL || undefined });
    try {
        const desktop = await browser.newContext({
            viewport: { width: 1440, height: 960 }, permissions: ['clipboard-read', 'clipboard-write'],
        });
        const page = await desktop.newPage();
        const errors = [];
        page.on('pageerror', error => errors.push(error.message));
        const open = async (p, url) => {
            await p.goto(url);
            await p.locator('.post').first().waitFor();
        };
        await open(page, base);
        const stage = page.getByRole('slider', { name: 'Replay stage' });
        await stage.focus();
        await page.keyboard.press('ArrowLeft');
        assert.equal(await stage.inputValue(), '4');
        assert.equal(await stage.evaluate(el => el === document.activeElement), true);
        assert.match(await page.locator('#stage-summary').innerText(), /No new posts or replies in stage 4/);
        await page.keyboard.press('ArrowRight');
        assert.match(await page.locator('#stage-summary').innerText(), /10 new messages in stage 5/);

        const first = page.locator('.post').first();
        const search = page.locator('#feed-search');
        await search.fill((await first.locator('.post-body').innerText()).slice(0, 27));
        assert.match(await first.locator('.replies').innerText(), /6 replies.*View full thread/);
        assert.ok(await first.locator('mark').count());
        await first.locator('.replies').click();
        const reply = first.locator('.reply .reply').first();
        await reply.waitFor();
        const id = await reply.getAttribute('id');
        await reply.locator(':scope > .thread-head .copy-link').click();
        const link = await page.evaluate(() => navigator.clipboard.readText());
        assert.equal(new URL(link).hash, '#' + id);
        assert.equal(new URL(link).searchParams.get('stage'), '5');
        await reply.locator(':scope > .thread-head .bookmark').click();
        await page.getByRole('button', { name: 'Saved posts', exact: true }).click();
        await page.locator('dialog .dialog-row button').first().click();
        assert.equal(await page.locator('.linked-post').getAttribute('id'), id);

        const mobile = await browser.newPage({ viewport: { width: 390, height: 844 } });
        mobile.on('pageerror', error => errors.push(error.message));
        await open(mobile, link);
        assert.equal(await mobile.locator('.linked-post').getAttribute('id'), id);
        assert.equal(await mobile.evaluate(() => document.activeElement.id), id);
        await mobile.locator('.mobile-nav [data-action=topics]').click();
        await mobile.getByRole('searchbox', { name: 'Find a topic' }).fill('pineapple');
        await mobile.locator('dialog .dialog-row button').click();
        await mobile.locator('#topic-title').filter({ hasText: /pineapple/i }).waitFor();
        const pineapple = mobile.url();
        assert.notEqual(new URL(pineapple).searchParams.get('topic'), new URL(link).searchParams.get('topic'));
        await mobile.reload();
        await mobile.locator('#topic-title').filter({ hasText: /pineapple/i }).waitFor();
        await mobile.locator('.stage-label').click();
        const replay = mobile.getByRole('dialog').getByRole('slider');
        await replay.focus();
        await mobile.keyboard.press('ArrowLeft');
        await mobile.keyboard.press('ArrowLeft');
        assert.equal(await replay.inputValue(), '3');
        await mobile.getByRole('button', { name: 'Close dialog' }).click();
        await mobile.locator('.replies:enabled').first().click();
        const mobileReply = mobile.locator('.reply').first();
        const mobileReplyId = await mobileReply.getAttribute('id');
        await mobile.context().grantPermissions(['clipboard-read', 'clipboard-write']);
        await mobileReply.locator(':scope > .thread-head .copy-link').click();
        const secondLink = await mobile.evaluate(() => navigator.clipboard.readText());
        const recipient = await browser.newPage();
        await open(recipient, secondLink);
        assert.match(await recipient.locator('#topic-title').innerText(), /pineapple/i);
        assert.equal(await recipient.locator('#current-stage').innerText(), 'Stage 3');
        assert.equal(await recipient.locator('.linked-post').getAttribute('id'), mobileReplyId);
        await mobile.goBack();
        await mobile.locator('.linked-post').waitFor();
        assert.equal(await mobile.locator('.linked-post').getAttribute('id'), id);
        await mobile.setViewportSize({ width: 320, height: 850 });
        assert.ok(await mobile.getByRole('button', { name: 'Share topic', exact: true }).isVisible());
        assert.ok(await mobile.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
        assert.deepEqual(errors, []);
        console.log('Passed desktop search and replay, reply bookmarks, mobile sharing, reload and browser Back.');
        console.log('Verified reply: ' + link);
    } finally {
        await browser.close();
    }
}

testReader(process.argv[2] || 'http://localhost:8000/').catch(error => {
    console.error(error);
    process.exitCode = 1;
});
