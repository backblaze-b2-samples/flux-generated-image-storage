import { Suspense } from "react";
import Link from "next/link";
import { ImagePlus } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { ImageLibrary } from "@/components/images/image-library";

export default function LibraryPage() {
  return (
    <div className="space-y-8">
      <div className="animate-fade-in flex flex-wrap items-start justify-between gap-4 border-b border-border pb-5">
        <div className="min-w-0">
          <h1 className="page-title">Library</h1>
          <p className="mt-1.5 max-w-prose text-sm text-muted-foreground">
            Every generated image under <code>flux/outputs/</code>, found through its user&apos;s
            manifest, in whichever tier it sits now. Thumbnails load through short-lived links.
          </p>
        </div>
        <Button asChild size="sm" className="h-8 shrink-0">
          <Link href="/generate">
            <ImagePlus aria-hidden="true" className="h-3.5 w-3.5" />
            Generate images
          </Link>
        </Button>
      </div>
      <div className="animate-fade-in-up stagger-2">
        <Suspense fallback={<Skeleton className="h-96 w-full" />}>
          <ImageLibrary />
        </Suspense>
      </div>
    </div>
  );
}
