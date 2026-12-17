"use client";

import { Suspense } from "react";
import { useSearchParams } from "next/navigation";

import { Skeleton } from "@/components/ui/skeleton";
import { GenerateForm } from "@/components/images/generate-form";
import { readGenerateDefaults } from "@/lib/image-links";

function GenerateFromUrl() {
  const params = useSearchParams();
  // `key` remounts the form when "Use these settings" brings new values.
  return <GenerateForm key={params.toString()} prefill={readGenerateDefaults(params)} />;
}

export default function GeneratePage() {
  return (
    <div className="space-y-8">
      <div className="animate-fade-in border-b border-border pb-5">
        <h1 className="page-title">Generate</h1>
        <p className="text-sm text-muted-foreground mt-1.5 max-w-prose">
          Text-to-image with FLUX.1 [schnell] on this machine: bf16 weights on a CUDA GPU, a GGUF
          Q8_0 transformer on Apple Silicon. Each image, its prompt metadata and a manifest line are
          written to B2, labelled AI-generated.
        </p>
      </div>
      <Suspense fallback={<Skeleton className="h-96 w-full" />}>
        <GenerateFromUrl />
      </Suspense>
    </div>
  );
}
