import type { NextConfig } from "next";

// The BSM AI Chrome extension (src/lib/extension.ts; tests/headers.test.mjs checks the two match).
const EXTENSION_ORIGIN = "chrome-extension://oagfbncmihdlcaafmlibdjljbfcoaaej";

const nextConfig: NextConfig = {
  // Only BSM AI itself and its own Chrome side panel may show these pages inside a frame, so no other site can
  // hide them under a fake page and trick an admin into clicking (Access page, approval cards).
  async headers() {
    return [
      {
        source: "/:path*",
        headers: [{ key: "Content-Security-Policy", value: `frame-ancestors 'self' ${EXTENSION_ORIGIN}` }],
      },
    ];
  },
  cacheComponents: true,
  partialPrefetching: true,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
