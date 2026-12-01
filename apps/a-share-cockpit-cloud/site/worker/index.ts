import { proxyRequest } from '../lib/cockpit-proxy.mjs';

// Original renderer and all market calculations remain on the loopback service.
export default {
  fetch(request: Request, env: Cloudflare.Env) {
    return proxyRequest(request, env);
  },
};
