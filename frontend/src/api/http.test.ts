import { afterEach, describe, expect, it, vi } from 'vitest';
import { httpApi, NOT_RESPONDING } from './http';

const NGINX_502 = '<html><head><title>502 Bad Gateway</title></head><body>nginx</body></html>';

function answer(status: number, body: string, type = 'application/json') {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(body, { status, headers: { 'Content-Type': type } })));
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('http mode errors', () => {
  it.each([502, 503, 504])('says the server is not responding when the web server answers %i', async status => {
    answer(status, NGINX_502, 'text/html');
    await expect(httpApi.listProjects()).rejects.toMatchObject({ status, message: NOT_RESPONDING });
  });

  it("shows the backend's own sentence, even for a 503", async () => {
    const sentence = 'The AI service is not available right now. Nothing was changed. Try again later.';
    answer(503, JSON.stringify({ detail: sentence }));
    await expect(httpApi.generatePlan('f-1')).rejects.toMatchObject({ status: 503, message: sentence });
  });

  it('names any other status the backend did not explain', async () => {
    answer(500, 'Internal Server Error', 'text/plain');
    await expect(httpApi.listProjects()).rejects.toMatchObject({ status: 500, message: 'The server answered 500.' });
  });

  it('says so when the request never reaches the server', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')));
    await expect(httpApi.listProjects()).rejects.toMatchObject({
      status: 0,
      message: 'Could not reach the server. Check your connection and try again.',
    });
  });
});
