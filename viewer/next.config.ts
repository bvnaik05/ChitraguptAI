import type { NextConfig } from "next";

const config: NextConfig = {
  async rewrites() {
    return [{
      source: "/source/:checksum/page",
      destination: "http://127.0.0.1:8000/artifacts/:checksum/page",
    }];
  },
};

export default config;
