"use client";

import { unwrap, type Schemas } from "@netfly/api-client";
import * as Dialog from "@radix-ui/react-dialog";
import { useQuery } from "@tanstack/react-query";
import { CreditCard, Radio, X } from "lucide-react";
import Link from "next/link";
import { Thumb } from "@/components/catalog/thumb";
import { Empty, Skeleton } from "@/components/ui/primitives";
import { api } from "@/lib/api";

/** Right-hand drawer shell shared by the dashboard tiles (same look as the Users drawer). */
function Drawer({
  open,
  onOpenChange,
  title,
  sub,
  children,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  sub?: string;
  children: React.ReactNode;
}) {
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-[140] bg-black/30" />
        <Dialog.Content
          aria-describedby={undefined}
          className="border-line bg-panel fixed inset-y-0 right-0 z-[141] w-[min(520px,94vw)] overflow-y-auto border-l shadow-2xl"
        >
          <div className="border-line bg-panel sticky top-0 flex items-center justify-between border-b px-5 py-3">
            <div className="min-w-0">
              <Dialog.Title className="font-semibold">{title}</Dialog.Title>
              {sub && <p className="text-muted text-[12.5px]">{sub}</p>}
            </div>
            <Dialog.Close
              aria-label="Close"
              className="hover:bg-hover grid size-8 place-items-center rounded-md"
            >
              <X className="size-4" />
            </Dialog.Close>
          </div>
          {children}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

function Loading() {
  return (
    <div className="space-y-2 p-5">
      {[0, 1, 2, 3].map((i) => (
        <Skeleton key={i} className="h-14" />
      ))}
    </div>
  );
}

const clock = (seconds: number) => {
  const s = Math.max(0, Math.floor(seconds));
  const h = Math.floor(s / 3600);
  const mm = String(Math.floor((s % 3600) / 60)).padStart(h ? 2 : 1, "0");
  const ss = String(s % 60).padStart(2, "0");
  return h ? `${h}:${mm}:${ss}` : `${mm}:${ss}`;
};

const ago = (iso: string) => {
  const min = Math.round((Date.now() - Date.parse(iso)) / 60_000);
  if (min < 1) return "just now";
  if (min < 60) return `${min} min ago`;
  const h = Math.floor(min / 60);
  return h < 24 ? `${h} h ${min % 60} min ago` : new Date(iso).toLocaleString();
};

/** Dashboard → “Watching now”: who is watching right now, and what. Refreshes while open. */
export function LiveViewersDrawer({
  open,
  onOpenChange,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const live = useQuery({
    queryKey: ["live-viewers"],
    enabled: open,
    refetchInterval: open ? 15_000 : false,
    queryFn: () => unwrap(api.GET("/api/v1/admin/dashboard/live")),
  });
  const rows = live.data ?? [];
  return (
    <Drawer
      open={open}
      onOpenChange={onOpenChange}
      title="Watching now"
      sub={
        live.data
          ? `${rows.length} viewer${rows.length === 1 ? "" : "s"} · updates every 15 s`
          : undefined
      }
    >
      {live.isPending ? (
        <Loading />
      ) : rows.length ? (
        <ul className="divide-line divide-y">
          {rows.map((v) => (
            <LiveRow key={v.user_id} viewer={v} />
          ))}
        </ul>
      ) : (
        <Empty icon={<Radio className="size-7" />} title="Nobody is watching right now">
          Viewers show up here while a title is playing.
        </Empty>
      )}
    </Drawer>
  );
}

function LiveRow({ viewer: v }: { viewer: Schemas["LiveViewer"] }) {
  const pct =
    v.position != null && v.duration ? Math.min(100, (v.position / v.duration) * 100) : null;
  return (
    <li className="flex items-center gap-3 px-5 py-3">
      <Thumb image={v.title?.poster} className="w-10" />
      <div className="min-w-0 flex-1">
        <p className="truncate font-medium">
          {v.full_name}{" "}
          <span className="text-muted font-normal">
            @{v.username}
            {v.profile ? ` · ${v.profile}` : ""}
          </span>
        </p>
        {v.title ? (
          <Link
            href={`/titles/${v.title.id}`}
            className="block truncate text-[13px] underline-offset-2 hover:underline"
          >
            {v.title.title}
            {v.episode && <span className="text-muted"> · {v.episode}</span>}
          </Link>
        ) : (
          <p className="text-muted text-[13px]">Title not reported yet</p>
        )}
        <div className="text-subtle mt-1 flex items-center gap-2 text-[12px]">
          {pct != null && (
            <span className="bg-raised h-1 w-20 overflow-hidden rounded-full" aria-hidden>
              <span className="bg-accent block h-full" style={{ width: `${pct}%` }} />
            </span>
          )}
          {v.position != null && (
            <span className="tabular">
              {clock(v.position)}
              {v.duration ? ` / ${clock(v.duration)}` : ""}
            </span>
          )}
          {v.since && <span>· started {ago(v.since)}</span>}
        </div>
      </div>
    </li>
  );
}

const STATUS_LABEL: Record<string, string> = { failed: "Failed", expired: "Expired" };

/** Dashboard → “Failed payments”: who tried to pay in the last 7 days and didn't get through. */
export function FailedPaymentsDrawer({
  open,
  onOpenChange,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const failed = useQuery({
    queryKey: ["failed-payments"],
    enabled: open,
    queryFn: () => unwrap(api.GET("/api/v1/admin/billing/failed-payments")),
  });
  const rows = failed.data ?? [];
  return (
    <Drawer
      open={open}
      onOpenChange={onOpenChange}
      title="Failed payments"
      sub={
        failed.data
          ? `${rows.length} attempt${rows.length === 1 ? "" : "s"} in the last 7 days · newest first`
          : undefined
      }
    >
      {failed.isPending ? (
        <Loading />
      ) : rows.length ? (
        <ul className="divide-line divide-y">
          {rows.map((p) => (
            <li key={p.id} className="px-5 py-3">
              <div className="flex items-baseline gap-2">
                <p className="min-w-0 flex-1 truncate font-medium">
                  {p.full_name} <span className="text-muted font-normal">@{p.username}</span>
                </p>
                <span className="shrink-0 rounded-full bg-red-500/10 px-2 py-0.5 text-[11.5px] font-medium text-red-600 dark:text-red-400">
                  {STATUS_LABEL[p.status] ?? p.status}
                </span>
              </div>
              <p className="text-muted mt-0.5 text-[13px]">
                {p.plan} · {p.currency === "TZS" ? "TSh" : p.currency} {p.amount.toLocaleString()} ·{" "}
                <span className="tabular">+{p.phone}</span>
                {p.network ? ` · ${p.network}` : ""}
                {p.attempt > 1 ? ` · attempt ${p.attempt}` : ""}
              </p>
              <p className="text-subtle mt-0.5 text-[12px]">
                {p.failure_reason ||
                  (p.status === "expired"
                    ? "No answer to the payment prompt"
                    : "No reason given")}{" "}
                · {ago(p.created_at)}
              </p>
            </li>
          ))}
        </ul>
      ) : (
        <Empty icon={<CreditCard className="size-7" />} title="No failed payments">
          Nobody&apos;s payment failed in the last 7 days.
        </Empty>
      )}
    </Drawer>
  );
}
