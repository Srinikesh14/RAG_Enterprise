import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  cacheComponents: true,
  partialPrefetching: true,
  async rewrites() {
    return [
      {
        source: "/api/backend/:path*",
        destination:
          process.env.RAG_BACKEND_URL
            ?? "http://127.0.0.1:8000/api/:path*",
      },
    ];
  },
};

export default nextConfig;
