import type { NextConfig } from "next";

const config: NextConfig = {
  output: process.env.CHITRAGUPT_CONTAINER_BUILD === "1" ? "standalone" : undefined,
};

export default config;
