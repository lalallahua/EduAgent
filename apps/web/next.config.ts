import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  experimental: { cpus: 1, proxyClientMaxBodySize: "51mb", proxyTimeout: 250_000 },
  async rewrites() {
    const gateway = process.env.API_GATEWAY_URL ?? "http://127.0.0.1:8000";
    return [{ source: "/api/eduagent/:path*", destination: gateway + "/:path*" }];
  },
};

export default nextConfig;
