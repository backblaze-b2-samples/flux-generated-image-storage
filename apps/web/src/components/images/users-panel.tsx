"use client";

import { useState } from "react";
import { ShieldAlert, Users } from "lucide-react";
import { toast } from "sonner";

import type { EraseResult } from "@flux-generated-image-storage/shared";
import { Badge } from "@/components/ui/badge";
import { Button, buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { ErrorState } from "@/components/ui/error-state";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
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
import { formatDate, humanizeBytes } from "@/lib/utils";
import { useEraseAudit, useEraseUser, useUsers } from "@/lib/queries";

/** Per-user stats, the erase run form, and the erase audit log. */
export function UsersPanel() {
  const users = useUsers();
  return (
    <div className="space-y-6">
      <Card>
        <CardHeader className="border-b border-border py-4 px-5">
          <CardTitle className="card-title">Users</CardTitle>
        </CardHeader>
        <CardContent className="p-0">
          {users.isLoading ? (
            <Skeleton className="m-5 h-24" />
          ) : users.isError ? (
            <ErrorState error={users.error} title="Couldn't load users" onRetry={() => users.refetch()} />
          ) : (users.data ?? []).length === 0 ? (
            <EmptyState icon={Users} title="No users yet" description="A user appears once an image is generated for them." />
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>User</TableHead>
                  <TableHead className="text-right">Images</TableHead>
                  <TableHead className="text-right">Recent</TableHead>
                  <TableHead className="text-right">Archive</TableHead>
                  <TableHead className="text-right">Stored</TableHead>
                  <TableHead>Last generated</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {users.data?.map((u) => (
                  <TableRow key={u.user}>
                    <TableCell className="font-mono text-xs">{u.user}</TableCell>
                    <TableCell className="text-right tabular-nums">{u.image_count}</TableCell>
                    <TableCell className="text-right tabular-nums">{u.recent_count}</TableCell>
                    <TableCell className="text-right tabular-nums">{u.archive_count}</TableCell>
                    <TableCell className="text-right tabular-nums">{humanizeBytes(u.bytes_stored)}</TableCell>
                    <TableCell className="text-xs">
                      {u.last_generated_at ? formatDate(u.last_generated_at) : "never"}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>
      <EraseForm users={(users.data ?? []).map((u) => u.user)} />
      <AuditLog />
    </div>
  );
}

function EraseForm({ users }: { users: string[] }) {
  const erase = useEraseUser();
  const [user, setUser] = useState("");
  const [dryRun, setDryRun] = useState(true);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [typed, setTyped] = useState("");
  const [result, setResult] = useState<EraseResult>();

  const submit = (asDryRun: boolean) =>
    erase.mutate(
      { user, dryRun: asDryRun },
      {
        onSuccess: (r) => {
          setResult(r);
          toast.success(r.dry_run ? "Erase planned" : "User erased", {
            description: `${r.version_count} stored version${r.version_count === 1 ? "" : "s"} ${r.dry_run ? "would be deleted" : "deleted"}.`,
          });
        },
        onError: (e) => toast.error("Erase failed", { description: e.message }),
      },
    );

  const onRun = () => {
    if (dryRun) submit(true);
    else {
      setTyped("");
      setConfirmOpen(true);
    }
  };

  return (
    <Card className="border-destructive/40">
      <CardHeader className="border-b border-destructive/30 py-4 px-5">
        <CardTitle className="card-title flex items-center gap-2">
          <ShieldAlert className="h-4 w-4 text-destructive" aria-hidden="true" />
          Erase a user
        </CardTitle>
      </CardHeader>
      <CardContent className="p-5 space-y-5">
        <p className="text-sm text-muted-foreground">
          Deletes every stored version and delete marker of the user&apos;s outputs (recent and
          archive) and their manifest, checks that none remain, and writes an audit record under{" "}
          <code>flux/audit/erase/</code>. Refused while a generation job for the user is queued or
          running.
        </p>
        <div className="grid gap-5 sm:grid-cols-2">
          <div className="space-y-2">
            <Label htmlFor="erase-user">User</Label>
            <Select value={user} onValueChange={(v) => { setUser(v); setResult(undefined); }}>
              <SelectTrigger id="erase-user" className="w-full">
                <SelectValue placeholder="Choose a user" />
              </SelectTrigger>
              <SelectContent>
                {users.map((u) => <SelectItem key={u} value={u}>{u}</SelectItem>)}
              </SelectContent>
            </Select>
          </div>
          <div className="space-y-2">
            <Label htmlFor="erase-dry-run">Dry run</Label>
            <div className="flex items-center gap-3">
              <Switch id="erase-dry-run" checked={dryRun} onCheckedChange={setDryRun} />
              <span className="text-sm text-muted-foreground">
                {dryRun ? "Lists every version, deletes nothing" : "Deletes for real (asks you to confirm)"}
              </span>
            </div>
          </div>
        </div>
        <div className="flex justify-end">
          <Button onClick={onRun} disabled={!user || erase.isPending} variant={dryRun ? "default" : "destructive"}>
            {erase.isPending ? "Working..." : dryRun ? "Plan erase" : "Erase user"}
          </Button>
        </div>
        {result && (
          <div className="space-y-2 text-sm">
            <div className="flex flex-wrap items-center gap-2">
              <Badge variant={result.status === "completed" ? "secondary" : "outline"}>{result.status}</Badge>
              <span>
                {result.version_count} version{result.version_count === 1 ? "" : "s"} for{" "}
                <span className="font-mono">{result.user}</span>
              </span>
              {result.audit_key && <span className="font-mono text-xs">{result.audit_key}</span>}
            </div>
            <ul className="max-h-56 overflow-auto rounded-md border border-border p-3 font-mono text-xs">
              {result.versions.map((v) => (
                <li key={`${v.key}@${v.version_id}`} className="break-all">
                  {v.is_delete_marker ? "[delete marker] " : ""}
                  {v.key} <span className="text-muted-foreground">@{v.version_id}</span>
                </li>
              ))}
            </ul>
          </div>
        )}
      </CardContent>
      <AlertDialog open={confirmOpen} onOpenChange={setConfirmOpen}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Erase {user}?</AlertDialogTitle>
            <AlertDialogDescription>
              Every stored version of this user&apos;s images, sidecars and manifest is deleted. This
              cannot be undone. Type the user id to confirm.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <Input
            value={typed}
            onChange={(e) => setTyped(e.target.value)}
            placeholder={user}
            aria-label="Type the user id to confirm"
            className="font-mono"
          />
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction
              className={buttonVariants({ variant: "destructive" })}
              disabled={typed !== user}
              onClick={() => submit(false)}
            >
              Erase user
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </Card>
  );
}

function AuditLog() {
  const audit = useEraseAudit();
  return (
    <Card>
      <CardHeader className="border-b border-border py-4 px-5">
        <CardTitle className="card-title">Erase audit log</CardTitle>
      </CardHeader>
      <CardContent className="p-0">
        {audit.isLoading ? (
          <Skeleton className="m-5 h-16" />
        ) : audit.isError ? (
          <ErrorState error={audit.error} title="Couldn't load the audit log" onRetry={() => audit.refetch()} />
        ) : (audit.data ?? []).length === 0 ? (
          <p className="p-5 text-sm text-muted-foreground">No erase has been applied yet.</p>
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Requested</TableHead>
                <TableHead>User</TableHead>
                <TableHead className="text-right">Versions</TableHead>
                <TableHead className="text-right">Objects</TableHead>
                <TableHead className="text-right">Remaining</TableHead>
                <TableHead>Status</TableHead>
                <TableHead>Record</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {audit.data?.map((r) => (
                <TableRow key={r.erase_id}>
                  <TableCell className="text-xs">{formatDate(r.requested_at)}</TableCell>
                  <TableCell className="font-mono text-xs">{r.user}</TableCell>
                  <TableCell className="text-right tabular-nums">{r.version_count}</TableCell>
                  <TableCell className="text-right tabular-nums">{r.object_count}</TableCell>
                  <TableCell className="text-right tabular-nums">{r.remaining_versions}</TableCell>
                  <TableCell>
                    <Badge variant={r.status === "completed" ? "secondary" : "destructive"}>{r.status}</Badge>
                  </TableCell>
                  <TableCell className="font-mono text-xs break-all">{r.audit_key}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </CardContent>
    </Card>
  );
}
