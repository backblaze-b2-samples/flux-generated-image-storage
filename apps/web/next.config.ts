import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  transpilePackages: ["@flux-generated-image-storage/shared"],
  images: { unoptimized: true },
};

export default nextConfig;
