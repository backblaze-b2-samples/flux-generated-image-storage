"use client";

import { useState } from "react";
import { Copy, Link2 } from "lucide-react";
import { toast } from "sonner";

import type { PresignedLink } from "@flux-generated-image-storage/shared";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { LINK_TTL_OPTIONS, isLinkTtl, loadPreferences, type LinkTtlSeconds } from "@/lib/preferences";
import { formatDate } from "@/lib/utils";
import { useCreateLink } from "@/lib/queries";

/** Mint a short-lived presigned GET for one image, with a 5 min / 15 min / 1 h selector. */
export function LinkDialog({ user, imageId }: { user: string; imageId: string }) {
  const [open, setOpen] = useState(false);
  const [ttl, setTtl] = useState<LinkTtlSeconds>(900);
  const [link, setLink] = useState<PresignedLink>();
  const create = useCreateLink();

  const onOpenChange = (next: boolean) => {
    setOpen(next);
    if (next) {
      setTtl(loadPreferences().defaultLinkTtl);
      setLink(undefined);
    }
  };

  const mint = () =>
    create.mutate(
      { user, imageId, expiresInSeconds: ttl },
      {
        onSuccess: setLink,
        onError: (e) => toast.error("Could not create the link", { description: e.message }),
      },
    );

  const copy = async () => {
    if (!link) return;
    try {
      await navigator.clipboard.writeText(link.url);
      toast.success("Link copied");
    } catch {
      toast.error("Copy failed: select the link and copy it manually");
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogTrigger asChild>
        <Button variant="outline" size="sm">
          <Link2 className="h-3.5 w-3.5" aria-hidden="true" />
          Get link
        </Button>
      </DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Delivery link</DialogTitle>
          <DialogDescription>
            A presigned GET for the key the manifest names now (recent or archive). The bucket stays
            private; the link stops working when it expires.
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-4">
          <Tabs
            value={String(ttl)}
            onValueChange={(v) => {
              const n = Number(v);
              if (isLinkTtl(n)) {
                setTtl(n);
                setLink(undefined);
              }
            }}
          >
            <TabsList aria-label="Link lifetime">
              {LINK_TTL_OPTIONS.map((o) => (
                <TabsTrigger key={o.seconds} value={String(o.seconds)}>
                  {o.label}
                </TabsTrigger>
              ))}
            </TabsList>
          </Tabs>
          {link ? (
            <div className="space-y-2">
              <div className="flex gap-2">
                <Input readOnly value={link.url} aria-label="Presigned link" className="font-mono text-xs" />
                <Button type="button" variant="outline" size="sm" onClick={copy}>
                  <Copy className="h-3.5 w-3.5" aria-hidden="true" />
                  Copy
                </Button>
              </div>
              <p className="text-xs text-muted-foreground">
                Expires {formatDate(link.expires_at)} · tier {link.tier} ·{" "}
                <span className="font-mono">{link.key}</span>
              </p>
            </div>
          ) : (
            <Button type="button" onClick={mint} disabled={create.isPending}>
              {create.isPending ? "Creating..." : "Create link"}
            </Button>
          )}
        </div>
      </DialogContent>
    </Dialog>
  );
}
