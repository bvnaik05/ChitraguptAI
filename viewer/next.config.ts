import type { NextConfig } from "next";

const config: NextConfig = {
  async rewrites() {
    return [{
      source: "/source/:checksum/page",
      destination: "http://127.0.0.1:8000/artifacts/:checksum/page",
    }, {
      source: "/lineage/sources/:edition/:checksum",
      destination: "http://127.0.0.1:8000/lineage/sources/:edition/:checksum",
    }];
  },
};

export default config;
