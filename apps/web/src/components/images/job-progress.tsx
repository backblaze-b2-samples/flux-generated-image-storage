"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { CheckCircle2, ExternalLink, Loader2, XCircle } from "lucide-react";

import type { GenerationJob } from "@flux-generated-image-storage/shared";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { findActiveJob, isJobActive, jobStageText } from "@/lib/generation";
import { imageHref } from "@/lib/image-links";
import { formatDate } from "@/lib/utils";
import { useJob, useJobs } from "@/lib/queries";

/**
 * The current job plus the recent job history held by the API process. Jobs
 * run one at a time on the GPU, so queued jobs wait.
 *
 * The current job is, in order: a row the user clicked, the job this page just
 * queued (`jobId`), or the newest active job from the API's job list, which is
 * what re-attaches the card after a reload. `onSucceeded` fires once when the
 * followed job is seen going from active to succeeded.
 */
export function JobProgress({
  jobId,
  idleText,
  onSucceeded,
}: {
  jobId?: string;
  idleText: string;
  onSucceeded?: (job: GenerationJob) => void;
}) {
  const { data: jobs = [] } = useJobs();
  const [selected, setSelected] = useState<string>();
  const [adopted, setAdopted] = useState<string>();
  const [queuedId, setQueuedId] = useState(jobId);
  if (jobId !== queuedId) {
    setQueuedId(jobId);
    setSelected(undefined);
  }
  const active = findActiveJob(jobs);
  if (!jobId && active && active.job_id !== adopted) setAdopted(active.job_id);

  const { data: job } = useJob(selected ?? jobId ?? adopted);

  const following = !selected && job !== undefined && job.job_id === (jobId ?? adopted);
  const seenActive = useRef<string | undefined>(undefined);
  useEffect(() => {
    if (!following || !job) return;
    if (isJobActive(job)) seenActive.current = job.job_id;
    else if (job.status === "succeeded" && seenActive.current === job.job_id) {
      seenActive.current = undefined;
      onSucceeded?.(job);
    }
  }, [following, job, onSucceeded]);

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader className="border-b border-border py-4 px-5">
          <CardTitle className="card-title">Current job</CardTitle>
        </CardHeader>
        <CardContent className="p-5 space-y-3 text-sm" aria-live="polite">
          {!job ? <p className="text-muted-foreground">{idleText}</p> : <JobCard job={job} />}
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="border-b border-border py-4 px-5">
          <CardTitle className="card-title">Recent jobs</CardTitle>
        </CardHeader>
        <CardContent className="p-0">
          {jobs.length === 0 ? (
            <p className="p-5 text-sm text-muted-foreground">No jobs since the API started.</p>
          ) : (
            <ul className="divide-y divide-border text-sm">
              {jobs.slice(0, 8).map((j) => (
                <li key={j.job_id}>
                  <button
                    type="button"
                    onClick={() => setSelected(j.job_id)}
                    aria-current={job?.job_id === j.job_id ? "true" : undefined}
                    aria-label={`Show job for ${j.user} (${j.status}) in Current job`}
                    className="flex w-full items-center justify-between gap-2 px-5 py-2.5 text-left hover:bg-muted/50 aria-[current=true]:bg-muted"
                  >
                    <div className="min-w-0">
                      <div className="truncate text-xs">{j.prompt}</div>
                      <div className="text-xs text-muted-foreground">
                        <span className="font-mono">{j.user}</span> · {j.num_images} image
                        {j.num_images === 1 ? "" : "s"} · {formatDate(j.created_at)}
                      </div>
                    </div>
                    {isJobActive(j) ? (
                      <span className="flex shrink-0 items-center gap-1 text-xs text-muted-foreground">
                        <Loader2 className="h-3 w-3 animate-spin" aria-hidden="true" />
                        {j.status === "running" && j.stage === "generating"
                          ? `${j.step}/${j.total_steps}`
                          : (j.stage ?? j.status)}
                      </span>
                    ) : (
                      <Badge variant={j.status === "failed" ? "destructive" : "secondary"}>
                        {j.status}
                      </Badge>
                    )}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
    </div>
  );
}

function JobCard({ job }: { job: GenerationJob }) {
  const text = jobStageText(job);
  const pct = job.total_steps > 0 ? Math.round((job.step / job.total_steps) * 100) : 0;
  return (
    <>
      <div className="flex items-center gap-2">
        {isJobActive(job) ? (
          <Loader2 className="h-4 w-4 shrink-0 animate-spin" aria-hidden="true" />
        ) : job.status === "succeeded" ? (
          <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" aria-hidden="true" />
        ) : (
          <XCircle className="h-4 w-4 shrink-0 text-destructive" aria-hidden="true" />
        )}
        <span className="font-medium">{text.label}</span>
      </div>
      <p className="line-clamp-2 text-xs text-muted-foreground">
        <span className="font-mono">{job.user}</span> · {job.prompt}
      </p>
      {text.showProgress && (
        // The kit's Progress does not forward `value` to the Radix root, so set
        // the ARIA attributes here; Radix spreads them over its defaults.
        <Progress
          value={pct}
          aria-label="Generation progress"
          aria-valuenow={pct}
          aria-valuetext={`${pct}%`}
          data-state={pct >= 100 ? "complete" : "loading"}
          data-value={pct}
        />
      )}
      {text.detail && <p className="text-muted-foreground">{text.detail}</p>}
      {job.error && <p className="text-destructive break-words">{job.error}</p>}
      {job.links.length > 0 && (
        <div className="space-y-2">
          <p className="text-xs text-muted-foreground">
            Delivery links (expire {formatDate(job.links[0].expires_at)}):
          </p>
          <div className="grid grid-cols-2 gap-2">
            {job.links.map((link) => (
              <div key={link.image_id} className="space-y-1">
                <Link href={imageHref(job.user, link.image_id)} className="block">
                  {/* eslint-disable-next-line @next/next/no-img-element -- presigned B2 URL */}
                  <img
                    src={link.url}
                    alt={`Generated image ${link.image_id}`}
                    className="aspect-square w-full rounded-md border border-border object-cover"
                  />
                </Link>
                <a
                  href={link.url}
                  target="_blank"
                  rel="noreferrer"
                  className="flex items-center gap-1 text-xs text-muted-foreground hover:underline"
                >
                  <ExternalLink className="h-3 w-3" aria-hidden="true" />
                  Open link
                </a>
              </div>
            ))}
          </div>
        </div>
      )}
    </>
  );
}
