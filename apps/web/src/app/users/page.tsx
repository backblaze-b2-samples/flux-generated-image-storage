import { UsersPanel } from "@/components/images/users-panel";

export default function UsersPage() {
  return (
    <div className="space-y-8">
      <div className="animate-fade-in border-b border-border pb-5">
        <h1 className="page-title">Users</h1>
        <p className="text-sm text-muted-foreground mt-1.5 max-w-prose">
          Per-user counts and bytes from the manifests. Erase removes everything a user generated,
          every stored version included, and leaves an audit record.
        </p>
      </div>
      <div className="animate-fade-in-up stagger-2">
        <UsersPanel />
      </div>
    </div>
  );
}
