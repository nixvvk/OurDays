const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const path = require('node:path');
const src = fs.readFileSync(path.join(__dirname, 'tv-launch.js'), 'utf8');
const page = 'https://album.local/tv.html';
const tick = () => new Promise(resolve => setImmediate(resolve));

function launch() {
  const mock = { calls: [], nodes: { message: {}, detail: {} }, opened: [], exited: false };
  vm.runInNewContext(src, {
    albumPage: page,
    document: {
      getElementById: name => mock.nodes[name],
      addEventListener: (_, listener) => { mock.press = code => listener({ keyCode: code, preventDefault() {} }); }
    },
    setTimeout: fn => { mock.timeout = fn; return 1; },
    clearTimeout: () => {},
    AbortController,
    fetch: (url, options) => new Promise((resolve, reject) => mock.calls.push({ url, options, resolve, reject })),
    location: { replace: url => mock.opened.push(url) },
    window: { tizen: { application: { getCurrentApplication: () => ({ exit: () => { mock.exited = true; } }) } } }
  });
  return mock;
}

test('launches the configured TV page with no cross-origin read access', async () => {
  const app = launch();
  app.press(13);
  assert.equal(app.calls.length, 1);
  const { url, options, resolve } = app.calls[0];
  assert.equal(url, page);
  assert.equal(options.method, 'HEAD');
  assert.equal(options.mode, 'no-cors');
  assert.equal(options.credentials, 'omit');
  assert.equal(options.redirect ?? 'follow', 'follow');
  resolve({ type: 'opaque', ok: false });
  await tick();
  assert.deepEqual(app.opened, [page]);
});

test('retry ignores a late response from a timed-out attempt', async () => {
  const app = launch();
  app.timeout();
  assert.match(app.nodes.detail.textContent, /Press OK/);
  assert.ok(app.calls[0].options.signal.aborted);
  app.press(13);
  app.calls[0].resolve({ ok: true });
  app.calls[1].reject(new Error('offline'));
  await tick();
  assert.deepEqual(app.opened, []);
  app.press(13);
  app.calls[2].resolve({ ok: true });
  await tick();
  assert.deepEqual(app.opened, [page]);
});

test('Back exits, even during startup', async () => {
  const app = launch();
  app.press(10009);
  app.calls[0].resolve({ ok: true });
  await tick();
  assert.ok(app.exited);
  assert.deepEqual(app.opened, []);
});
