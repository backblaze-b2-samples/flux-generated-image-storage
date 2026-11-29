"use client";

import { useEffect, useRef, useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { ImagePlus } from "lucide-react";
import { toast } from "sonner";

import type { GenerateImagesRequest } from "@flux-generated-image-storage/shared";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  Form,
  FormControl,
  FormDescription,
  FormField,
  FormItem,
  FormLabel,
  FormMessage,
} from "@/components/ui/form";
import { JobProgress } from "@/components/images/job-progress";
import { activeModel } from "@/lib/generation";
import { BATCH_OPTIONS, STEP_OPTIONS, type GenerateDefaults } from "@/lib/image-links";
import { USER_ID_RE, loadPreferences } from "@/lib/preferences";
import { useGenerateImages, useModels, useUsers } from "@/lib/queries";

const RESOLUTION_OPTIONS = ["512", "768", "1024", "landscape", "portrait"] as const;
const DEFAULT_PROMPT_HINT = "A ceramic teapot on a wooden table in morning light, product photo";

const schema = z.object({
  user: z.string().regex(USER_ID_RE, "Lowercase letters, digits, '_' and '-'"),
  prompt: z.string().trim().min(1, "Describe the image").max(2000),
  seed: z
    .string()
    .regex(/^\d*$/, "Whole number, or leave blank for random")
    .refine((v) => v === "" || Number(v) <= 4294967291, "At most 4294967291"),
  resolution: z.enum(RESOLUTION_OPTIONS),
  num_inference_steps: z.string(),
  num_images: z.string(),
});

type Values = z.infer<typeof schema>;

function initialValues(prefill: GenerateDefaults): Values {
  const resolution = prefill.resolution ?? "768";
  return {
    user: prefill.user ?? "demo-user",
    prompt: prefill.prompt ?? "",
    seed: prefill.seed ?? "",
    resolution: (RESOLUTION_OPTIONS as readonly string[]).includes(resolution)
      ? (resolution as Values["resolution"])
      : "768",
    num_inference_steps: prefill.num_inference_steps ?? "4",
    num_images: "2",
  };
}

export function GenerateForm({ prefill }: { prefill: GenerateDefaults }) {
  const { data: models = [] } = useModels();
  const { data: users = [] } = useUsers();
  const generate = useGenerateImages();
  const [jobId, setJobId] = useState<string>();
  const hydrated = useRef(false);
  const form = useForm<Values>({ resolver: zodResolver(schema), defaultValues: initialValues(prefill) });
  const model = activeModel(models);
  const deviceError = models[0]?.device_error;

  // URL ("Use these settings") wins; otherwise start from the saved default user.
  useEffect(() => {
    if (hydrated.current) return;
    hydrated.current = true;
    if (!prefill.user) form.setValue("user", loadPreferences().defaultUser);
  }, [form, prefill]);

  const onSubmit = (v: Values) => {
    const body: GenerateImagesRequest = {
      user: v.user,
      prompt: v.prompt.trim(),
      seed: v.seed === "" ? null : Number(v.seed),
      resolution: v.resolution,
      num_inference_steps: Number(v.num_inference_steps),
      num_images: Number(v.num_images),
    };
    generate.mutate(body, {
      onSuccess: (job) => {
        setJobId(job.job_id);
        toast.success("Generation queued", { description: `User ${job.user}` });
      },
      onError: (e) => toast.error("Could not queue the batch", { description: e.message }),
    });
  };

  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_360px]">
      <Form {...form}>
        <form onSubmit={form.handleSubmit(onSubmit)} className="space-y-6">
          <Card>
            <CardHeader className="border-b border-border py-4 px-5">
              <CardTitle className="card-title">Prompt</CardTitle>
            </CardHeader>
            <CardContent className="p-5 space-y-4">
              <FormField control={form.control} name="prompt" render={({ field }) => (
                <FormItem>
                  <FormLabel>Prompt</FormLabel>
                  <FormControl>
                    <Textarea rows={3} placeholder={DEFAULT_PROMPT_HINT} {...field} />
                  </FormControl>
                  <FormDescription>
                    Stored in the user&apos;s manifest and the image&apos;s sidecar, never in object
                    metadata or the PNG itself.
                  </FormDescription>
                  <FormMessage />
                </FormItem>
              )} />
              <FormField control={form.control} name="user" render={({ field }) => (
                <FormItem>
                  <FormLabel>User</FormLabel>
                  <FormControl>
                    <Input list="user-options" placeholder="demo-user" className="font-mono w-72" {...field} />
                  </FormControl>
                  <datalist id="user-options">
                    {users.map((u) => <option key={u.user} value={u.user} />)}
                  </datalist>
                  <FormDescription>
                    Pick an existing user or type a new id. Outputs land under{" "}
                    <code>flux/outputs/recent/&lt;user&gt;/</code>.
                  </FormDescription>
                  <FormMessage />
                </FormItem>
              )} />
            </CardContent>
          </Card>

          <div className="flex items-center justify-end gap-3">
            {deviceError && <p className="text-xs text-destructive">{deviceError}</p>}
            <Button type="submit" disabled={generate.isPending || !!deviceError}>
              <ImagePlus className="h-4 w-4" aria-hidden="true" />
              {generate.isPending ? "Queuing..." : "Generate images"}
            </Button>
          </div>

          <Card>
            <CardHeader className="border-b border-border py-4 px-5">
              <CardTitle className="card-title">Settings</CardTitle>
            </CardHeader>
            <CardContent className="p-5 grid gap-4 sm:grid-cols-2">
              <SelectField form={form} name="resolution" label="Resolution"
                hint="768 is the local default; 1024 is the reference-run size on a 48 GB GPU."
                options={
                  model
                    ? model.resolutions.map((r) => ({ value: r.name, label: `${r.name} (${r.width}x${r.height})` }))
                    : RESOLUTION_OPTIONS.map((r) => ({ value: r, label: r }))
                } />
              <SelectField form={form} name="num_inference_steps" label="Steps"
                hint="schnell is distilled for 1 to 4 steps; 4 gives the best detail."
                options={STEP_OPTIONS.map((s) => ({ value: String(s), label: `${s} step${s === 1 ? "" : "s"}` }))} />
              <SelectField form={form} name="num_images" label="Images"
                hint="Batch size 1 to 4. Default: 2."
                options={BATCH_OPTIONS.map((n) => ({ value: String(n), label: `${n} image${n === 1 ? "" : "s"}` }))} />
              <FormField control={form.control} name="seed" render={({ field }) => (
                <FormItem>
                  <FormLabel>Seed</FormLabel>
                  <FormControl><Input inputMode="numeric" placeholder="Random" className="font-mono" {...field} /></FormControl>
                  <FormDescription>Blank picks a random seed; it is still recorded. Image i uses seed + i.</FormDescription>
                  <FormMessage />
                </FormItem>
              )} />
              <p className="sm:col-span-2 text-xs text-muted-foreground">
                {model ? (
                  <>
                    Runs <span className="font-mono">{model.label}</span> on{" "}
                    <span className="font-mono">{model.device}</span>, revision{" "}
                    <span className="font-mono">{model.revision.slice(0, 12)}</span>, guidance 0.0.
                  </>
                ) : (
                  "Checking which weights this machine runs..."
                )}
              </p>
            </CardContent>
          </Card>
        </form>
      </Form>
      <JobProgress
        jobId={jobId}
        idleText="Submit the form to queue a batch. The first run downloads the pinned weights from huggingface.co (accept the FLUX.1 [schnell] terms and set HF_TOKEN first); this card shows the load, each step, then short-lived links to the new images."
      />
    </div>
  );
}

type SelectName = "resolution" | "num_inference_steps" | "num_images";

function SelectField({
  form,
  name,
  label,
  hint,
  options,
}: {
  form: ReturnType<typeof useForm<Values>>;
  name: SelectName;
  label: string;
  hint: string;
  options: { value: string; label: string }[];
}) {
  return (
    <FormField control={form.control} name={name} render={({ field }) => (
      <FormItem>
        <FormLabel>{label}</FormLabel>
        <Select onValueChange={field.onChange} value={field.value}>
          <FormControl>
            <SelectTrigger className="w-full"><SelectValue placeholder="Loading..." /></SelectTrigger>
          </FormControl>
          <SelectContent>
            {options.map((o) => <SelectItem key={o.value} value={o.value}>{o.label}</SelectItem>)}
          </SelectContent>
        </Select>
        <FormDescription>{hint}</FormDescription>
        <FormMessage />
      </FormItem>
    )} />
  );
}
