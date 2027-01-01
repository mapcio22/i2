const MAX_BYTES = 5 * 1024 * 1024;

export default {
  async email(message, env) {
    if (message.rawSize > MAX_BYTES) return message.setReject('Message too large (5 MB max)');
    const body = await new Response(message.raw).arrayBuffer();
    let res = null;
    // A sleeping app can need a moment to wake up, so retry on network errors and 5xx.
    for (const wait of [0, 5000, 15000]) {
      if (wait) await new Promise((done) => setTimeout(done, wait));
      res = await fetch(env.INBOX_URL, {
        method: 'POST',
        headers: {
          Authorization: `Bearer ${env.INBOX_INGEST_SECRET}`,
          'Content-Type': 'message/rfc822',
          'X-Envelope-To': encodeURIComponent(message.to),
          'X-Envelope-From': encodeURIComponent(message.from),
        },
        body,
      }).catch(() => null);
      if (res && res.status < 500) break;
    }
    if (!res) throw new Error('INBOX unreachable');
    if (res.status === 404) return message.setReject('Unknown mailbox');
    if (!res.ok) throw new Error(`INBOX responded ${res.status}`);
  },
};
