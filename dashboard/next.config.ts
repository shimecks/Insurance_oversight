import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Other worktrees and the repo root may have their own lockfiles.
  turbopack: { root: import.meta.dirname },
};

export default nextConfig;
