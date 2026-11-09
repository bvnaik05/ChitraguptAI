import type { NextConfig } from "next";
import { apiOrigin } from "./app/intake-api";

const config: NextConfig = {
  output: process.env.CHITRAGUPT_CONTAINER_BUILD === "1" ? "standalone" : undefined,
  async rewrites() {
    return [{
      source: "/source/:checksum/page",
      destination: apiOrigin() + "/artifacts/:checksum/page",
    }, {
      source: "/lineage/sources/:edition/:checksum",
      destination: apiOrigin() + "/lineage/sources/:edition/:checksum",
    }];
  },
};

export default config;
