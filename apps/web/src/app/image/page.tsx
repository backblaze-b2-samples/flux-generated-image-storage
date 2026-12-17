"use client";

import { Suspense } from "react";
import { useSearchParams } from "next/navigation";

import { Skeleton } from "@/components/ui/skeleton";
import { ImageDetail } from "@/components/images/image-detail";

function DetailFromUrl() {
  const params = useSearchParams();
  return <ImageDetail user={params.get("user") ?? undefined} imageId={params.get("id") ?? undefined} />;
}

export default function ImagePage() {
  return (
    <div className="space-y-8">
      <div className="animate-fade-in border-b border-border pb-5">
        <h1 className="page-title">Image</h1>
        <p className="text-sm text-muted-foreground mt-1.5 max-w-prose">
          The manifest entry resolves the image to its current key, recent or archive.
        </p>
      </div>
      <Suspense fallback={<Skeleton className="h-96 w-full" />}>
        <DetailFromUrl />
      </Suspense>
    </div>
  );
}
