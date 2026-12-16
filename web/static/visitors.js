(() => {
  const welcome = document.querySelector('[data-visitor-welcome]');
  if (!welcome || !window.fetch) return;

  const report = (kind) => fetch(welcome.dataset.endpoint, {
    method: 'POST', credentials: 'same-origin', cache: 'no-store',
    headers: {
      'X-CSRFToken': welcome.dataset.csrf, 'Accept': 'application/json',
      'X-BBMOD-Visit': kind, 'X-BBMOD-Automation': navigator.webdriver ? '1' : '0'
    },
    keepalive: kind === 'interaction',
    signal: window.AbortSignal?.timeout?.(8000)
  });

  // A quick click can arrive while the browser is still getting its signed
  // cookie. Remember just the boolean, never a key, element or pointer position.
  const events = ['pointerdown', 'click', 'touchstart', 'keydown', 'wheel'];
  let interacted = false;
  let eligible = false;
  const detach = () => events.forEach(type => document.removeEventListener(type, onInput, true));
  const confirm = () => report('interaction').catch(() => {});
  function onInput(event) {
    if (!event.isTrusted || document.visibilityState !== 'visible') return;
    interacted = true;
    detach();
    if (eligible) confirm();
  }

  const count = async () => {
    try {
      const response = await report('view');
      if (!response.ok || response.status === 204) return;
      const data = await response.json();
      if (!Number.isSafeInteger(data.visitor_number) || data.visitor_number < 1 ||
          !Number.isSafeInteger(data.total_visitors) || data.total_visitors < 1) return;
      welcome.querySelector('[data-visitor-greeting]').textContent = `欢迎你，第${data.visitor_number}位好兄弟`;
      welcome.querySelector('[data-visitor-total]').textContent = `累计发放 ${data.total_visitors} 个浏览器编号`;
      eligible = data.interacted_today === false;
      if (eligible && interacted) confirm();
    } catch (_) {
      // Counting must never interrupt browsing.
    } finally {
      if (!eligible) detach();
    }
  };
  function start() {
    events.forEach(type => document.addEventListener(type, onInput, {capture: true, passive: true}));
    // Serialize first-time requests in browsers with Web Locks.
    if (navigator.locks) navigator.locks.request('bbmod-visitor', count).catch(detach);
    else count();
  }
  if (document.prerendering) document.addEventListener('prerenderingchange', start, {once: true});
  else start();
})();
