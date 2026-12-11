import type { NextConfig } from "next";

// Static export: the site is plain files built from the pipeline's JSON
// snapshot (web/public/data), so it can be hosted on any static host and
// every number shipped is the audited snapshot itself.
const nextConfig: NextConfig = {
  output: "export",
  // GitHub Pages serves the site under /<repo>; CI sets NEXT_BASE_PATH.
  basePath: process.env.NEXT_BASE_PATH || undefined,
  trailingSlash: true,
  images: { unoptimized: true },
};

export default nextConfig;
