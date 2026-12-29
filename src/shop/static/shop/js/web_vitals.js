(() => {
  const endpoint = '/ux/events/';
  const deviceClass = window.matchMedia('(max-width: 767px)').matches ? 'mobile' : 'desktop';
  const csrfToken = document.querySelector('meta[name="csrf-token"]')?.content || '';
  const pendingKey = 'open-car-fleet-heart-action';
  const vitalNames = new Set(['LCP', 'INP', 'CLS', 'TTFB', 'FCP']);

  const send = (payload) => {
    const body = JSON.stringify({ ...payload, device_class: deviceClass });
    fetch(endpoint, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken },
      body,
      keepalive: true,
    }).catch(() => {});
  };

  const reportVital = (metric, value) => {
    if (vitalNames.has(metric) && Number.isFinite(value) && value >= 0) {
      send({ type: 'web_vital', metric, value: value / 1000 });
    }
  };

  const navigation = performance.getEntriesByType('navigation')[0];
  if (navigation) {
    reportVital('TTFB', navigation.responseStart - navigation.startTime);
  }

  if ('PerformanceObserver' in window) {
    try {
      new PerformanceObserver((list) => {
        const entry = list.getEntries().at(-1);
        if (entry) reportVital('FCP', entry.startTime);
      }).observe({ type: 'paint', buffered: true });
    } catch { /* Browser does not support this entry type. */ }
    try {
      new PerformanceObserver((list) => {
        const entry = list.getEntries().at(-1);
        if (entry) reportVital('LCP', entry.startTime);
      }).observe({ type: 'largest-contentful-paint', buffered: true });
    } catch { /* Browser does not support this entry type. */ }
    try {
      let cls = 0;
      new PerformanceObserver((list) => {
        for (const entry of list.getEntries()) {
          if (!entry.hadRecentInput) cls += entry.value;
        }
        send({ type: 'web_vital', metric: 'CLS', value: cls });
      }).observe({ type: 'layout-shift', buffered: true });
    } catch { /* Browser does not support this entry type. */ }
    try {
      new PerformanceObserver((list) => {
        const entry = list.getEntries().at(-1);
        if (entry) reportVital('INP', entry.duration);
      }).observe({ type: 'event', buffered: true, durationThreshold: 40 });
    } catch { /* Browser does not support this entry type. */ }
  }

  const reportHeart = (action, outcome) => send({ type: 'heart', action, outcome });

  const originalFetch = window.fetch;
  let firstApiCallSent = false;
  window.fetch = (...args) => {
    const requestUrl = typeof args[0] === 'string' ? args[0] : args[0]?.url;
    if (!firstApiCallSent && requestUrl?.includes('/api/')) {
      firstApiCallSent = true;
      send({ type: 'api_ttfc', value: (performance.now() / 1000), consumer_class: 'browser' });
    }
    return originalFetch(...args);
  };

  document.querySelectorAll('[data-heart-action]').forEach((element) => {
    element.addEventListener('submit', () => {
      const action = element.dataset.heartAction;
      if (action) {
        reportHeart(action, 'attempt');
        sessionStorage.setItem(pendingKey, action);
      }
    });
    element.addEventListener('change', () => {
      if (element.matches('select') && element.dataset.heartAction) {
        reportHeart(element.dataset.heartAction, 'attempt');
        sessionStorage.setItem(pendingKey, element.dataset.heartAction);
      }
    });
  });
  document.querySelectorAll('[data-heart-click]').forEach((element) => {
    element.addEventListener('click', () => {
      const action = element.dataset.heartClick;
      if (action) {
        reportHeart(action, 'attempt');
        sessionStorage.setItem(pendingKey, action);
      }
    });
  });

  const pendingAction = sessionStorage.getItem(pendingKey);
  if (pendingAction && document.body.dataset.authenticated === 'true') {
    reportHeart(pendingAction, 'success');
    sessionStorage.removeItem(pendingKey);
  }
})();
