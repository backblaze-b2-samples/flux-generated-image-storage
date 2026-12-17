"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { Archive, ImageIcon, ImagePlus, RotateCcw, Trash2 } from "lucide-react";
import { toast } from "sonner";

import type { ImageRecord } from "@flux-generated-image-storage/shared";
import { Badge } from "@/components/ui/badge";
import { Button, buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { ErrorState } from "@/components/ui/error-state";
import { Skeleton } from "@/components/ui/skeleton";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { LinkDialog } from "@/components/images/link-dialog";
import { activeModel } from "@/lib/generation";
import {
  archiveHrefForImage,
  generateHrefFromImage,
  imageLoadFailure,
  libraryHref,
  resolutionName,
} from "@/lib/image-links";
import { formatDate, humanizeBytes } from "@/lib/utils";
import { useDeleteImage, useImage, useImageLink, useModels } from "@/lib/queries";

/** One image: the picture, its full manifest entry, keys, checksum and actions. */
export function ImageDetail({ user, imageId }: { user?: string; imageId?: string }) {
  const image = useImage(user, imageId);
  if (!user || !imageId) {
    return (
      <EmptyState
        icon={ImageIcon}
        title="No image selected"
        description="Open an image from the Library."
        action={<Button asChild size="sm"><Link href="/">Go to the Library</Link></Button>}
      />
    );
  }
  if (image.isLoading) return <Skeleton className="h-[480px] w-full" />;
  if (image.isError || !image.data) {
    const failure = imageLoadFailure(image.error);
    return (
      <div>
        <ErrorState
          error={image.error}
          title={failure.title}
          description={
            failure.retry
              ? undefined
              : `No image ${imageId} for user ${user}: it was deleted, or its user was erased.`
          }
          onRetry={failure.retry ? () => image.refetch() : undefined}
        />
        {!failure.retry && (
          <div className="-mt-6 flex flex-wrap justify-center gap-2 pb-12">
            <Button asChild size="sm">
              <Link href={libraryHref()}>Back to the Library</Link>
            </Button>
            <Button asChild variant="outline" size="sm">
              <Link href="/generate">
                <ImagePlus className="h-3.5 w-3.5" aria-hidden="true" />
                Generate images
              </Link>
            </Button>
          </div>
        )}
      </div>
    );
  }
  return <Detail record={image.data} />;
}

function Detail({ record }: { record: ImageRecord }) {
  const router = useRouter();
  const link = useImageLink(record);
  const { data: models = [] } = useModels();
  const remove = useDeleteImage();
  const presets = activeModel(models)?.resolutions ?? [];

  const onDelete = () =>
    remove.mutate(
      record,
      {
        onSuccess: () => {
          toast.success("Image deleted", {
            description: "Every stored version and its manifest line are gone.",
          });
          router.push("/");
        },
        onError: (e) => toast.error("Delete failed", { description: e.message }),
      },
    );

  const rows: [string, React.ReactNode][] = [
    ["Image id", record.image_id],
    ["User", record.user],
    ["Tier", record.tier],
    ["Current key", record.output_key],
    ["Metadata sidecar", record.metadata_key],
    ["SHA-256", record.sha256],
    ["Size", `${humanizeBytes(record.size_bytes)} (${record.size_bytes} bytes)`],
    ["Dimensions", `${record.width}x${record.height}`],
    ["Seed", `${record.seed} (batch index ${record.batch_index})`],
    ["Steps / guidance", `${record.num_inference_steps} / ${record.guidance_scale}`],
    ["Model", `${record.model} (${record.model_license})`],
    ["Model revision", record.model_revision],
    ["Quantization", record.quantization],
    ["Device", record.device ?? "unknown"],
    ["Diffusers / torch", `${record.diffusers_version ?? "?"} / ${record.torch_version ?? "?"}`],
    ["Generation time", `${record.generation_seconds} s per image`],
    ["Created", formatDate(record.created_at)],
    ["Archived", record.archived_at ? formatDate(record.archived_at) : "not yet"],
  ];

  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_420px]">
      <Card className="overflow-hidden">
        <div className="flex items-center justify-center bg-muted">
          {link.data ? (
            // eslint-disable-next-line @next/next/no-img-element -- presigned B2 URL
            <img src={link.data.url} alt={record.prompt} className="max-h-[70vh] w-auto object-contain" />
          ) : (
            <Skeleton className="aspect-square w-full rounded-none" />
          )}
        </div>
        <CardContent className="p-5 space-y-3">
          <p className="text-sm">{record.prompt}</p>
          <div className="flex flex-wrap gap-1.5">
            <Badge variant={record.tier === "archive" ? "secondary" : "outline"}>{record.tier}</Badge>
            <Badge variant="outline">AI-generated</Badge>
          </div>
          <div className="flex flex-wrap gap-2">
            <LinkDialog user={record.user} imageId={record.image_id} />
            <Button asChild variant="outline" size="sm">
              <Link href={generateHrefFromImage(record, resolutionName(record, presets))}>
                <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                Use these settings
              </Link>
            </Button>
            {record.tier === "recent" && (
              <Button asChild variant="outline" size="sm">
                <Link href={archiveHrefForImage(record)}>
                  <Archive className="h-3.5 w-3.5" aria-hidden="true" />
                  Preview archiving
                </Link>
              </Button>
            )}
            <AlertDialog>
              <AlertDialogTrigger asChild>
                <Button variant="destructive" size="sm" disabled={remove.isPending}>
                  <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                  Delete
                </Button>
              </AlertDialogTrigger>
              <AlertDialogContent>
                <AlertDialogHeader>
                  <AlertDialogTitle>Delete this image?</AlertDialogTitle>
                  <AlertDialogDescription>
                    Removes its manifest line, then every stored version of the PNG and its sidecar.
                    This cannot be undone. To remove everything a user generated, erase the user on
                    the Users page instead.
                  </AlertDialogDescription>
                </AlertDialogHeader>
                <AlertDialogFooter>
                  <AlertDialogCancel>Cancel</AlertDialogCancel>
                  <AlertDialogAction className={buttonVariants({ variant: "destructive" })} onClick={onDelete}>
                    Delete image
                  </AlertDialogAction>
                </AlertDialogFooter>
              </AlertDialogContent>
            </AlertDialog>
          </div>
          <p className="text-xs text-muted-foreground">
            An image cannot be edited: its prompt, seed, model and revision are its provenance. Use
            these settings opens Generate pre-filled to create a new one.
          </p>
        </CardContent>
      </Card>
      <Card>
        <CardHeader className="border-b border-border py-4 px-5">
          <CardTitle className="card-title">Manifest entry</CardTitle>
        </CardHeader>
        <CardContent className="p-0">
          <dl className="divide-y divide-border text-sm">
            {rows.map(([label, value]) => (
              <div key={label} className="grid grid-cols-[140px_minmax(0,1fr)] gap-3 px-5 py-2">
                <dt className="text-muted-foreground">{label}</dt>
                <dd className="break-all font-mono text-xs leading-5">{value}</dd>
              </div>
            ))}
          </dl>
        </CardContent>
      </Card>
    </div>
  );
}
