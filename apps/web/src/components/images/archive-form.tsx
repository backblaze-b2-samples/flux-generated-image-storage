"use client";

import { useState } from "react";
import Link from "next/link";
import { Archive } from "lucide-react";
import { toast } from "sonner";

import type { AgeJobResult } from "@flux-generated-image-storage/shared";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Progress } from "@/components/ui/progress";
import { Switch } from "@/components/ui/switch";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { ageProgressText } from "@/lib/age-progress";
import { imageHref } from "@/lib/image-links";
import { formatDate } from "@/lib/utils";
import { useAgeJob, useAgeProgress, useUsers } from "@/lib/queries";

const ALL = "__all__";

/**
 * Run the age job: move outputs older than N days from outputs/recent/ to
 * outputs/archive/<user>/<yyyy-mm>/, dry run first. `as_of` previews a future date.
 */
export function ArchiveForm({ initialUser, initialDays }: { initialUser?: string; initialDays?: string }) {
  const { data: users = [] } = useUsers();
  const age = useAgeJob();
  const [user, setUser] = useState(initialUser ?? ALL);
  const [days, setDays] = useState(initialDays ?? "");
  const [asOf, setAsOf] = useState("");
  const [dryRun, setDryRun] = useState(true);
  const [result, setResult] = useState<AgeJobResult>();
  const daysValid = days === "" || /^\d+$/.test(days);
  // A real run moves one image every few seconds: poll its counts meanwhile.
  const realRunPending = age.isPending && age.variables?.dry_run === false;
  const { data: progress } = useAgeProgress(realRunPending);

  const run = () => {
    // The previous result describes another run: never leave it on screen.
    setResult(undefined);
    age.mutate(
      {
        user: user === ALL ? null : user,
        older_than_days: days === "" ? null : Number(days),
        // A date picker gives a calendar day; age as of the end of that day (UTC).
        as_of: asOf ? `${asOf}T23:59:59Z` : null,
        dry_run: dryRun,
      },
      {
        onSuccess: (r) => {
          setResult(r);
          toast.success(r.dry_run ? "Dry run complete" : "Age job applied", {
            description: `${r.moves.length} output${r.moves.length === 1 ? "" : "s"} ${r.dry_run ? "would move" : "moved"}.`,
          });
        },
        onError: (e) => toast.error("Age job failed", { description: e.message }),
      },
    );
  };

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader className="border-b border-border py-4 px-5">
          <CardTitle className="card-title">Age job</CardTitle>
        </CardHeader>
        <CardContent className="p-5 grid gap-5 sm:grid-cols-2">
          <div className="space-y-2">
            <Label htmlFor="age-user">User</Label>
            <Select value={user} onValueChange={setUser}>
              <SelectTrigger id="age-user" className="w-full"><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value={ALL}>All users</SelectItem>
                {users.map((u) => (
                  <SelectItem key={u.user} value={u.user}>
                    {u.user} ({u.recent_count} recent)
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <div className="space-y-2">
            <Label htmlFor="age-days">Older than (days)</Label>
            <Input
              id="age-days"
              inputMode="numeric"
              placeholder="30"
              value={days}
              onChange={(e) => setDays(e.target.value.trim())}
              aria-invalid={!daysValid}
              className="font-mono"
            />
            <p className={daysValid ? "text-xs text-muted-foreground" : "text-xs text-destructive"}>
              {daysValid ? "Leave empty for the server default, ARCHIVE_AFTER_DAYS (30)." : "Whole days only."}
            </p>
          </div>
          <div className="space-y-2">
            <Label htmlFor="age-as-of">As of</Label>
            <Input id="age-as-of" type="date" value={asOf} onChange={(e) => setAsOf(e.target.value)} />
            <p className="text-xs text-muted-foreground">
              Leave empty for now; set a future date to preview aging.
            </p>
          </div>
          <div className="space-y-2">
            <Label htmlFor="age-dry-run">Dry run</Label>
            <div className="flex items-center gap-3">
              <Switch id="age-dry-run" checked={dryRun} onCheckedChange={setDryRun} />
              <span className="text-sm text-muted-foreground">
                {dryRun ? "Lists the moves, changes nothing" : "Copies, verifies, rewrites manifests, then deletes recent copies"}
              </span>
            </div>
          </div>
          <div className="sm:col-span-2 flex justify-end">
            <Button onClick={run} disabled={age.isPending || !daysValid} variant={dryRun ? "default" : "destructive"}>
              <Archive className="h-4 w-4" aria-hidden="true" />
              {age.isPending ? "Running..." : dryRun ? "Preview moves" : "Archive now"}
            </Button>
          </div>
        </CardContent>
      </Card>

      {realRunPending && <AgeRunProgress text={ageProgressText(progress)} />}

      {result && (
        <Card>
          <CardHeader className="border-b border-border py-4 px-5">
            <CardTitle className="card-title flex flex-wrap items-center gap-2">
              {result.dry_run ? "Proposed moves" : "Applied moves"}
              <Badge variant="outline">{result.moves.length}</Badge>
            </CardTitle>
          </CardHeader>
          <CardContent className="p-0">
            <p className="px-5 py-3 text-xs text-muted-foreground">
              Cutoff {formatDate(result.cutoff)} ({result.older_than_days} days before{" "}
              {formatDate(result.as_of)}). {result.kept_count} recent output
              {result.kept_count === 1 ? "" : "s"} stay.
            </p>
            {(result.orphan_keys.length > 0 || result.stale_versions.length > 0) && (
              <div className="mx-5 mb-3 space-y-1 rounded-md border border-border p-3">
                <p className="text-sm font-medium">
                  Sweep {result.dry_run ? "would remove" : "removed"} {result.orphan_keys.length}{" "}
                  unreferenced object{result.orphan_keys.length === 1 ? "" : "s"} and{" "}
                  {result.stale_versions.length} stale archive version
                  {result.stale_versions.length === 1 ? "" : "s"}
                </p>
                <ul className="max-h-40 overflow-auto font-mono text-xs">
                  {result.orphan_keys.map((key) => (
                    <li key={key} className="break-all">{key}</li>
                  ))}
                  {result.stale_versions.map((v) => (
                    <li key={`${v.key}@${v.version_id}`} className="break-all">
                      {v.key} <span className="text-muted-foreground">@{v.version_id}</span>
                    </li>
                  ))}
                </ul>
              </div>
            )}
            {result.skipped_users.length > 0 && (
              <p className="px-5 pb-3 text-xs text-muted-foreground">
                Skipped while being erased:{" "}
                <span className="font-mono">{result.skipped_users.join(", ")}</span>
              </p>
            )}
            {result.failures.length > 0 && (
              <div className="mx-5 mb-3 space-y-1 rounded-md border border-destructive/40 p-3" role="alert">
                <p className="text-sm font-medium text-destructive">
                  {result.failures.length} image{result.failures.length === 1 ? "" : "s"} could not be
                  moved and stay recent; the rest of the run continued.
                </p>
                <ul className="space-y-1 text-xs">
                  {result.failures.map((f) => (
                    <li key={`${f.user}/${f.image_id}`} className="break-all">
                      <Link href={imageHref(f.user, f.image_id)} className="font-mono hover:underline">
                        {f.user}/{f.image_id}
                      </Link>
                      : {f.error}
                    </li>
                  ))}
                </ul>
              </div>
            )}
            {result.moves.length > 0 && (
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>User</TableHead>
                    <TableHead>Image</TableHead>
                    <TableHead>Created</TableHead>
                    <TableHead>To key</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {result.moves.map((m) => (
                    <TableRow key={`${m.user}/${m.image_id}`}>
                      <TableCell className="font-mono text-xs">{m.user}</TableCell>
                      <TableCell className="font-mono text-xs">
                        <Link href={imageHref(m.user, m.image_id)} className="hover:underline">{m.image_id}</Link>
                      </TableCell>
                      <TableCell className="text-xs">{formatDate(m.created_at)}</TableCell>
                      <TableCell className="font-mono text-xs break-all">{m.to_key}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
          </CardContent>
        </Card>
      )}
    </div>
  );
}

function AgeRunProgress({ text }: { text: ReturnType<typeof ageProgressText> }) {
  return (
    <Card>
      <CardHeader className="border-b border-border py-4 px-5">
        <CardTitle className="card-title">Archiving</CardTitle>
      </CardHeader>
      <CardContent className="p-5 space-y-3 text-sm" aria-live="polite">
        <p className="font-medium">{text.label}</p>
        {text.percent !== null && (
          // The kit's Progress does not forward `value` to the Radix root, so set
          // the ARIA attributes here; Radix spreads them over its defaults.
          <Progress
            value={text.percent}
            aria-label="Archive progress"
            aria-valuenow={text.percent}
            aria-valuetext={`${text.percent}%`}
          />
        )}
        {text.detail && <p className="text-muted-foreground">{text.detail}</p>}
      </CardContent>
    </Card>
  );
}
