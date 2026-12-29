/**
 * RetainIQ Lightweight JavaScript Event-Tracking SDK
 * Supports pseudonymous distinct IDs, session tracking, client-side event IDs
 * for idempotency, and DPDP consent gating.
 */
(function (global) {
  function generateId(prefix) {
    if (global.crypto && typeof global.crypto.randomUUID === 'function') {
      return prefix + '_' + global.crypto.randomUUID().replace(/-/g, '').slice(0, 16);
    }
    return prefix + '_' + Date.now().toString(36) + '_' + Math.random().toString(36).slice(2, 10);
  }

  function readStorage(key) {
    try {
      return global.localStorage.getItem(key);
    } catch (_e) {
      return null;
    }
  }

  function writeStorage(key, val) {
    try {
      global.localStorage.setItem(key, val);
    } catch (_e) {
      // ignore storage errors
    }
  }

  var RetainIQ = {
    _config: {
      endpoint: '/api/v1/events',
      apiKey: null,
      authToken: null,
      source: 'web_sdk',
      dataEnvironment: 'production',
      consentGranted: true,
    },
    _distinctId: null,
    _sessionId: null,

    init: function (options) {
      options = options || {};
      this._config = Object.assign({}, this._config, options);
      this._distinctId = options.distinctId || readStorage('riq_distinct_id') || generateId('anon');
      writeStorage('riq_distinct_id', this._distinctId);
      this._sessionId = readStorage('riq_session_id') || generateId('sess');
      writeStorage('riq_session_id', this._sessionId);
      return this;
    },

    setConsent: function (granted) {
      this._config.consentGranted = Boolean(granted);
    },

    identify: function (distinctId, traits) {
      if (!distinctId) return;
      this._distinctId = String(distinctId);
      writeStorage('riq_distinct_id', this._distinctId);
      if (traits) {
        return this.track('user_logged_in', Object.assign({ page_or_feature: '/login' }, traits));
      }
    },

    resetSession: function () {
      this._sessionId = generateId('sess');
      writeStorage('riq_session_id', this._sessionId);
    },

    getDistinctId: function () {
      return this._distinctId || generateId('anon');
    },

    getSessionId: function () {
      return this._sessionId || generateId('sess');
    },

    page: function (pagePath, extraProps) {
      return this.track('page_viewed', Object.assign({ page_or_feature: pagePath || global.location.pathname }, extraProps));
    },

    track: async function (eventName, properties, options) {
      if (!this._config.consentGranted) {
        return { status: 'skipped_no_consent', event_name: eventName };
      }
      options = options || {};
      var props = Object.assign({}, properties || {});
      var pageOrFeature = options.page_or_feature || props.page_or_feature || props.feature || global.location.pathname;
      delete props.page_or_feature;

      var payload = {
        event_id: options.event_id || generateId('evt'),
        distinct_id: options.distinct_id || this.getDistinctId(),
        event_name: eventName,
        event_timestamp: options.event_timestamp || new Date().toISOString(),
        session_id: options.session_id || this.getSessionId(),
        page_or_feature: pageOrFeature,
        properties: props,
        source: options.source || this._config.source,
        data_environment: options.data_environment || this._config.dataEnvironment,
        is_test_data: Boolean(options.is_test_data || this._config.dataEnvironment === 'test'),
      };

      var headers = { 'Content-Type': 'application/json' };
      if (this._config.apiKey) {
        headers['X-API-Key'] = this._config.apiKey;
      } else if (this._config.authToken) {
        headers['Authorization'] = 'Bearer ' + this._config.authToken;
      }

      var response = await fetch(this._config.endpoint, {
        method: 'POST',
        headers: headers,
        body: JSON.stringify(payload),
      });
      var data = await response.json().catch(function () { return {}; });
      if (!response.ok) {
        throw new Error(data.detail || 'Event capture failed (' + response.status + ')');
      }
      return Object.assign({}, data, { sent_payload: payload });
    },
  };

  global.RetainIQ = RetainIQ;
})(window);
