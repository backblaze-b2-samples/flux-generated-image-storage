"use client";

import { Suspense } from "react";
import { useSearchParams } from "next/navigation";

import { Skeleton } from "@/components/ui/skeleton";
import { ArchiveForm } from "@/components/images/archive-form";

function ArchiveFromUrl() {
  const params = useSearchParams();
  return (
    <ArchiveForm
      key={params.toString()}
      initialUser={params.get("user") ?? undefined}
      initialDays={params.get("days") ?? undefined}
    />
  );
}

export default function ArchivePage() {
  return (
    <div className="space-y-8">
      <div className="animate-fade-in border-b border-border pb-5">
        <h1 className="page-title">Archive</h1>
        <p className="text-sm text-muted-foreground mt-1.5 max-w-prose">
          Move outputs older than N days to <code>flux/outputs/archive/&lt;user&gt;/&lt;yyyy-mm&gt;/</code>.
          Each move copies, verifies size and checksum, points the manifest at the new key, then
          deletes the recent copy. Age comes from the manifest, not from object dates.
        </p>
      </div>
      <Suspense fallback={<Skeleton className="h-96 w-full" />}>
        <ArchiveFromUrl />
      </Suspense>
    </div>
  );
}
