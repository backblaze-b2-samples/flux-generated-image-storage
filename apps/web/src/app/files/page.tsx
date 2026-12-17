import { FileBrowser } from "@/components/files/file-browser";

export default function FilesPage() {
  return (
    <div className="space-y-8">
      <div className="animate-fade-in border-b border-border pb-5">
        <div className="min-w-0">
          <h1 className="page-title">Bucket Explorer</h1>
          <p className="mt-1.5 max-w-prose text-sm text-muted-foreground">
            Every object in the bucket, newest first. Click one to preview it. Outputs, manifests
            and audit records under <code>flux/</code> are deleted from the Library or the Users
            page, so their manifests and audit trail stay consistent.
          </p>
        </div>
      </div>
      <div className="animate-fade-in-up stagger-2">
        <FileBrowser />
      </div>
    </div>
  );
}
