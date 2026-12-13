// Runs in the signed widget before navigation to the album's TV view.
(function () {
  'use strict';
  var albumPage = document.currentScript.getAttribute('data-album');
  var message = document.getElementById('message');
  var detail = document.getElementById('detail');
  var pending = null;
  var leaving = false;

  function stop() {
    if (!pending) return;
    clearTimeout(pending.timer);
    if (pending.controller) pending.controller.abort();
    pending = null;
  }

  function start() {
    if (pending || leaving) return;
    message.textContent = 'Opening the album…';
    detail.textContent = 'Connecting to your home server.';
    var run = { controller: typeof AbortController === 'function' ? new AbortController() : null };
    pending = run;
    function fail() {
      if (run !== pending) return;
      stop();
      message.textContent = 'The album is not reachable';
      detail.textContent = 'Check the network and server address. Press OK to retry or Back to exit.';
    }
    run.timer = setTimeout(fail, 8000);
    // Hosted pages need no CORS grant for navigation. A cross-origin HEAD
    // returns an opaque response, whose status cannot be inspected.
    var options = { method: 'HEAD', mode: 'no-cors', cache: 'no-store', credentials: 'omit' };
    if (run.controller) options.signal = run.controller.signal;
    fetch(albumPage, options).then(function (response) {
      if (pending !== run) return;
      if (response.type !== 'opaque' && !response.ok) return fail();
      location.replace(albumPage);
      leaving = true;
      stop();
    }).catch(fail);
  }

  document.addEventListener('keydown', function (event) {
    if (event.keyCode === 13 || event.key === 'Enter') {
      event.preventDefault();
      start();
    }
    if (event.keyCode === 10009 || event.key === 'XF86Back' || event.key === 'Escape') {
      event.preventDefault();
      leaving = true;
      stop();
      if (window.tizen) window.tizen.application.getCurrentApplication().exit();
      else history.back();
    }
  });
  start();
}());
