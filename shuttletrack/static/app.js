// ShuttleTrack – small progressive enhancements. Every page works without JavaScript.
(function () {
  'use strict';

  // CI-3 / FR-4.5: regions marked data-refresh="60" reload their content every N seconds.
  document.querySelectorAll('[data-refresh]').forEach(function (el) {
    var seconds = Number(el.getAttribute('data-refresh')) || 60;
    var url = el.getAttribute('data-url');
    setInterval(function () {
      fetch(url, { credentials: 'same-origin', headers: { 'X-Requested-With': 'fetch' } })
        .then(function (r) { if (r.status === 401 || r.redirected) { window.location.reload(); return null; } return r.ok ? r.text() : null; })
        .then(function (html) { if (html !== null) el.innerHTML = html; })
        .catch(function () { /* keep the last good content when offline */ });
    }, seconds * 1000);
  });

  // UI-8: show a progress indicator when a submit takes longer than 2 seconds.
  document.querySelectorAll('form[data-progress]').forEach(function (form) {
    form.addEventListener('submit', function () {
      var btn = form.querySelector('[type="submit"]');
      if (!btn) return;
      setTimeout(function () { btn.disabled = true; btn.insertAdjacentHTML('afterbegin', '<span class="spinner" aria-hidden="true"></span> '); }, 2000);
    });
  });

  // UI-7: simple confirmation for buttons marked data-confirm (pages also have server-side confirmation steps).
  document.querySelectorAll('[data-confirm]').forEach(function (btn) {
    btn.addEventListener('click', function (e) { if (!window.confirm(btn.getAttribute('data-confirm'))) e.preventDefault(); });
  });

  // Route editor: add / remove / move stop rows (UC-09 step 4).
  var editor = document.querySelector('[data-stop-editor]');
  if (editor) {
    var renumber = function () {
      editor.querySelectorAll('li').forEach(function (li, i) {
        li.querySelector('.seq').textContent = i + 1;
        var minutes = li.querySelector('input[name="minutes"]');
        minutes.readOnly = i === 0; minutes.placeholder = i === 0 ? 'start' : 'min';
        if (i === 0) minutes.value = '';
      });
    };
    editor.addEventListener('click', function (e) {
      var li = e.target.closest('li'); if (!li) return;
      if (e.target.matches('[data-up]') && li.previousElementSibling) li.parentNode.insertBefore(li, li.previousElementSibling);
      if (e.target.matches('[data-down]') && li.nextElementSibling) li.parentNode.insertBefore(li.nextElementSibling, li);
      if (e.target.matches('[data-remove]') && editor.querySelectorAll('li').length > 1) li.remove();
      renumber();
    });
    var add = document.querySelector('[data-add-stop]');
    if (add) add.addEventListener('click', function () {
      var last = editor.querySelector('li:last-child');
      var copy = last.cloneNode(true);
      copy.querySelector('select').value = ''; copy.querySelector('input[name="minutes"]').value = '';
      editor.appendChild(copy); renumber();
    });
    var loop = document.querySelector('#is_loop');
    var loopField = document.querySelector('[data-loop-field]');
    if (loop && loopField) { var sync = function () { loopField.hidden = !loop.checked; }; loop.addEventListener('change', sync); sync(); }
    renumber();
  }

  // Schedule form: switch between typed trip times and the generator (FR-8.2).
  var modes = document.querySelectorAll('input[name="mode"]');
  if (modes.length) {
    var sync = function () {
      var mode = document.querySelector('input[name="mode"]:checked').value;
      document.querySelectorAll('[data-mode]').forEach(function (el) { el.hidden = el.getAttribute('data-mode') !== mode; });
    };
    modes.forEach(function (m) { m.addEventListener('change', sync); }); sync();
  }
})();
