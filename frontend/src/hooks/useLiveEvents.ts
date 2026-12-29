import { useEffect, useState } from 'react';
import { apiRequest, getToken } from '../services/api';
import { LiveEventItem } from '../types';

export function useLiveEvents(enabled = true) {
  const [events, setEvents] = useState<LiveEventItem[]>([]);
  const [connected, setConnected] = useState(false);

  useEffect(() => {
    if (!enabled) return;
    const token = getToken();
    if (!token) return;

    // Initial backfill from PostgreSQL/DB
    apiRequest<{ events: LiveEventItem[] }>('/events/recent?limit=40')
      .then((res) => setEvents(res.events || []))
      .catch(() => {});

    const es = new EventSource(`/api/v1/live/stream?token=${encodeURIComponent(token)}`);
    es.addEventListener('connected', () => setConnected(true));
    es.addEventListener('customer_event', (evt) => {
      try {
        const parsed = JSON.parse((evt as MessageEvent).data) as LiveEventItem;
        setEvents((prev) => {
          if (prev.some((e) => e.event_id === parsed.event_id)) return prev;
          return [parsed, ...prev].slice(0, 80);
        });
      } catch {
        // ignore malformed event
      }
    });
    es.onerror = () => setConnected(false);

    return () => {
      setConnected(false);
      es.close();
    };
  }, [enabled]);

  return { events, connected, setEvents };
}
