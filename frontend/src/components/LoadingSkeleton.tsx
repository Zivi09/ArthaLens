import React from "react";
import { Loader2 } from "lucide-react";

interface LoadingSkeletonProps {
  ticker: string;
}

export const LoadingSkeleton: React.FC<LoadingSkeletonProps> = ({ ticker }) => {
  return (
    <div className="space-y-5" role="status" aria-live="polite">
      <div className="flex items-center gap-2.5 rounded-xl border border-amber-200 bg-amber-50 px-4 py-2.5 text-xs text-amber-950">
        <Loader2 className="h-4 w-4 shrink-0 animate-spin text-amber-700" />
        <span>
          Fetching live market data &amp; running 5-agent research for{" "}
          <strong>{ticker}</strong>...
        </span>
      </div>

      {/* Dimmed skeleton preview matching the live Summary layout */}
      <div className="pointer-events-none space-y-4 opacity-50" aria-hidden="true">
        <div className="rounded-2xl border border-[#E6E4DD] bg-white p-4 sm:p-6">
          <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
            <div className="space-y-2.5">
              <div className="h-3.5 w-44 animate-pulse rounded bg-zinc-200" />
              <div className="h-7 w-64 animate-pulse rounded bg-zinc-200 sm:w-72" />
              <div className="h-3 w-56 animate-pulse rounded bg-zinc-100 sm:w-64" />
            </div>
            <div className="space-y-2 sm:text-right">
              <div className="h-8 w-32 animate-pulse rounded bg-zinc-200 sm:ml-auto" />
              <div className="flex gap-2 sm:justify-end">
                <div className="h-6 w-16 animate-pulse rounded bg-zinc-100" />
                <div className="h-6 w-16 animate-pulse rounded bg-zinc-100" />
                <div className="h-6 w-16 animate-pulse rounded bg-zinc-100" />
              </div>
            </div>
          </div>
        </div>

        <div className="grid gap-4 lg:grid-cols-12">
          <div className="space-y-4 rounded-2xl border border-[#E6E4DD] bg-white p-4 sm:p-6 lg:col-span-5">
            <div className="flex justify-between">
              <div className="h-4 w-24 animate-pulse rounded bg-zinc-100" />
              <div className="h-5 w-24 animate-pulse rounded-full bg-zinc-100" />
            </div>
            <div className="flex items-center gap-4">
              <div className="h-20 w-32 animate-pulse rounded-xl bg-zinc-100" />
              <div className="space-y-2">
                <div className="h-4 w-36 animate-pulse rounded bg-zinc-200" />
                <div className="h-3 w-28 animate-pulse rounded bg-zinc-100" />
              </div>
            </div>
            <div className="h-20 w-full animate-pulse rounded-xl bg-zinc-100" />
          </div>

          <div className="space-y-3 rounded-2xl border border-[#E6E4DD] bg-white p-4 sm:p-6 lg:col-span-7">
            <div className="h-4 w-44 animate-pulse rounded bg-zinc-200" />
            <div className="h-14 w-full animate-pulse rounded-lg bg-zinc-100" />
            <div className="h-14 w-full animate-pulse rounded-lg bg-zinc-100" />
            <div className="h-14 w-full animate-pulse rounded-lg bg-zinc-100" />
          </div>
        </div>

        <div className="space-y-3 rounded-2xl border border-[#E6E4DD] bg-white p-4 sm:p-6">
          <div className="h-4 w-32 animate-pulse rounded bg-zinc-200" />
          <div className="h-16 w-full animate-pulse rounded-lg bg-zinc-100" />
        </div>
      </div>
    </div>
  );
};
