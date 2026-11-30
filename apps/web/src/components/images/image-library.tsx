"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Archive, Clock, ImageIcon, ImagePlus, Loader2 } from "lucide-react";

import type { ImageRecord } from "@flux-generated-image-storage/shared";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { ErrorState } from "@/components/ui/error-state";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { imageHref } from "@/lib/image-links";
import { formatDate, humanizeBytes } from "@/lib/utils";
import { useImageLink, useImages, useUsers } from "@/lib/queries";

const ALL = "__all__";
/** Search waits this long after the last keystroke before querying the API. */
export const SEARCH_DEBOUNCE_MS = 300;
/**
 * Cards rendered per "page". Each thumbnail mints a delivery link (a POST, in
 * the API's write rate-limit tier of 60 per minute by default), so the grid
 * grows on request instead of minting a link for every image at once.
 */
export const LIBRARY_PAGE_SIZE = 24;
const TIERS = [
  { value: "all", label: "All tiers" },
  { value: "recent", label: "Recent" },
  { value: "archive", label: "Archive" },
];

/**
 * The sample's asset explorer, scoped to `flux/outputs/`: one card per manifest
 * entry, filterable by user and tier, with a thumbnail through a short-lived
 * presigned link. The full-bucket view stays at /files.
 */
export function ImageLibrary() {
  // `/?user=<name>` (e.g. "View in Library" after a job) opens filtered to that user.
  const initialUser = useSearchParams().get("user");
  const [user, setUser] = useState(initialUser || ALL);
  const [tier, setTier] = useState("all");
  const [q, setQ] = useState("");
  const [search, setSearch] = useState("");
  useEffect(() => {
    const t = setTimeout(() => setSearch(q.trim()), SEARCH_DEBOUNCE_MS);
    return () => clearTimeout(t);
  }, [q]);
  const { data: users = [] } = useUsers();
  const images = useImages(user === ALL ? undefined : user, tier, search || undefined);
  const searching = q.trim() !== search || images.isPlaceholderData;
  const items = images.data?.items ?? [];
  const [shown, setShown] = useState(LIBRARY_PAGE_SIZE);
  const filterKey = `${user}|${tier}|${search}`;
  const [lastFilter, setLastFilter] = useState(filterKey);
  if (filterKey !== lastFilter) {
    setLastFilter(filterKey);
    setShown(LIBRARY_PAGE_SIZE);
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end gap-3">
        <Select value={user} onValueChange={setUser}>
          <SelectTrigger className="w-52" aria-label="User"><SelectValue /></SelectTrigger>
          <SelectContent>
            <SelectItem value={ALL}>All users</SelectItem>
            {users.map((u) => (
              <SelectItem key={u.user} value={u.user}>
                {u.user} ({u.image_count})
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <Select value={tier} onValueChange={setTier}>
          <SelectTrigger className="w-40" aria-label="Tier"><SelectValue /></SelectTrigger>
          <SelectContent>
            {TIERS.map((t) => <SelectItem key={t.value} value={t.value}>{t.label}</SelectItem>)}
          </SelectContent>
        </Select>
        <Input
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="Search prompt or image id"
          aria-label="Search images"
          className="w-64"
        />
        {searching && (
          <span role="status" className="flex items-center gap-1.5 self-center text-xs text-muted-foreground">
            <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
            Searching...
          </span>
        )}
      </div>

      {images.isLoading ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
          {[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-72 w-full" />)}
        </div>
      ) : images.isError ? (
        <ErrorState error={images.error} title="Couldn't load images" onRetry={() => images.refetch()} />
      ) : items.length === 0 ? (
        search || user !== ALL || tier !== "all" ? (
          <EmptyState
            icon={ImageIcon}
            title={search ? `No images match "${search}"` : "No images match these filters"}
            description="Search looks in prompts and image ids, ignoring case. Clear the search or widen the user and tier filters."
          />
        ) : (
          <EmptyState
            icon={ImageIcon}
            title="No images here yet"
            description="Generate a batch and each image appears with its manifest entry."
            action={
              <Button asChild size="sm">
                <Link href="/generate">
                  <ImagePlus className="h-3.5 w-3.5" aria-hidden="true" />
                  Generate images
                </Link>
              </Button>
            }
          />
        )
      ) : (
        <div
          className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 transition-opacity data-[stale=true]:opacity-60"
          data-stale={images.isPlaceholderData}
          aria-busy={images.isPlaceholderData}
        >
          {items.slice(0, shown).map((r) => <ImageCard key={`${r.user}/${r.image_id}`} record={r} />)}
        </div>
      )}
      {items.length > shown && (
        <div className="flex items-center justify-center gap-3">
          <span className="text-xs text-muted-foreground">
            Showing {shown} of {items.length} images
          </span>
          <Button variant="outline" size="sm" onClick={() => setShown((n) => n + LIBRARY_PAGE_SIZE)}>
            Show more
          </Button>
        </div>
      )}
    </div>
  );
}

function ImageCard({ record }: { record: ImageRecord }) {
  const link = useImageLink(record);
  return (
    <Card className="overflow-hidden">
      <Link
        href={imageHref(record.user, record.image_id)}
        className="block aspect-square bg-muted"
        aria-label={`Open image ${record.image_id}`}
      >
        {link.data ? (
          // eslint-disable-next-line @next/next/no-img-element -- presigned B2 URL, not a static asset
          <img
            src={link.data.url}
            alt={record.prompt}
            loading="lazy"
            className="h-full w-full object-cover"
          />
        ) : (
          <Skeleton className="h-full w-full rounded-none" />
        )}
      </Link>
      <CardContent className="p-4 space-y-2">
        <Link
          href={imageHref(record.user, record.image_id)}
          className="line-clamp-2 text-sm font-medium hover:underline"
        >
          {record.prompt}
        </Link>
        <div className="flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
          <Badge variant={record.tier === "archive" ? "secondary" : "outline"}>
            {record.tier === "archive" ? <Archive aria-hidden="true" /> : <Clock aria-hidden="true" />}
            {record.tier}
          </Badge>
          <Badge variant="outline">AI-generated</Badge>
          <span className="font-mono">{record.user}</span>
          <span>· seed {record.seed}</span>
        </div>
        <div className="text-xs text-muted-foreground">
          {formatDate(record.created_at)} · {record.width}x{record.height} ·{" "}
          {humanizeBytes(record.size_bytes)}
        </div>
      </CardContent>
    </Card>
  );
}
