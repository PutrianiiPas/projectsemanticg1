"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import {
  ArrowLeft,
  CheckCircle2,
  Code2,
  Copy,
  Info,
  RefreshCw,
} from "lucide-react";

import {
  type FileDetail,
  getAnalysis,
  getFileDetail,
  getLatestAnalysisId,
} from "@/lib/api";

const STATUS_STYLES: Record<string, string> = {
  Added: "bg-[#F2DDCC] text-[#80583E]",
  Modified: "bg-[#FFDCC9] text-[#994A18]",
  Deleted: "bg-[#F5D5D0] text-[#8A2C1F]",
};

type Status = "loading" | "ready" | "empty" | "error";

export default function CodeInspectorPage() {
  const [detail, setDetail] = useState<FileDetail | null>(null);
  const [runId, setRunId] = useState<string | null>(null);
  const [status, setStatus] = useState<Status>("loading");
  const [error, setError] = useState("");
  const [isSwitching, setIsSwitching] = useState(false);
  const [copied, setCopied] = useState(false);

  // Resolve ?run=&file= (falling back to the latest analysis and its top file).
  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      try {
        const params = new URLSearchParams(window.location.search);
        const run = params.get("run") ?? (await getLatestAnalysisId());
        if (!run) {
          if (!cancelled) setStatus("empty");
          return;
        }
        let fileId = params.get("file");
        if (!fileId) {
          const analysis = await getAnalysis(run);
          fileId = analysis.affected_files[0]?.id ?? null;
        }
        if (!fileId) {
          if (!cancelled) setStatus("empty");
          return;
        }
        const result = await getFileDetail(run, fileId, params.get("chunk") ?? undefined);
        if (!cancelled) {
          setRunId(run);
          setDetail(result);
          setStatus("ready");
        }
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Could not load the code detail.");
          setStatus("error");
        }
      }
    };
    load();
    return () => {
      cancelled = true;
    };
  }, []);

  const showSegment = async (chunkId: string) => {
    if (!detail || !runId || chunkId === detail.primary_match) return;
    setIsSwitching(true);
    try {
      setDetail(await getFileDetail(runId, detail.id, chunkId));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load that section.");
    } finally {
      setIsSwitching(false);
    }
  };

  if (status !== "ready" || !detail || !runId) {
    return <PageState status={status} error={error} />;
  }

  const currentFile = detail;
  const affectedLines = currentFile.code.filter((line) => line.highlighted);
  const firstLine = currentFile.code[0]?.number ?? 1;
  const lastLine = currentFile.code[currentFile.code.length - 1]?.number ?? firstLine;
  const activity = currentFile.bpmn_activity;
  const changeDetail = activity.details.find(
    (d) => !["connections", "source", "target", "documentation"].includes(d.field)
  );
  const alignment = currentFile.alignment.relevance / 100;

  const copyCode = async () => {
    try {
      const lines = affectedLines.length ? affectedLines : currentFile.code;
      await navigator.clipboard.writeText(lines.map((line) => line.content).join("\n"));
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      alert("Unable to copy code.");
    }
  };

  const copyPath = async () => {
    try {
      await navigator.clipboard.writeText(currentFile.path);
      alert("File path copied!");
    } catch {
      alert("Unable to copy file path.");
    }
  };

  return (
    <main className="min-h-screen bg-[#FFF1E6] px-5 py-8 md:px-10">
      <div className="mx-auto max-w-[1400px]">

        {/* Page Header */}
        <div className="mb-9 flex flex-col justify-between gap-5 xl:flex-row xl:items-center">
          <div className="flex flex-wrap items-center gap-4">
            <h1 className="font-mono text-3xl font-bold text-black md:text-[42px]">
              Code Impact Detail
            </h1>

            <span className="rounded-md bg-[#EEDDD0] px-3 py-1.5 font-serif text-xs text-[#5F493B]">
              Project: {currentFile.project}
            </span>
          </div>

          <button
            onClick={copyPath}
            className="flex items-center gap-3 self-start rounded-xl bg-white px-3 py-2.5 text-left transition hover:shadow-sm"
          >
            <div className="rounded-md bg-[#F0EBE8] p-2 text-[#F28C45]">
              <Code2 size={23} />
            </div>

            <div>
              <p className="text-sm font-semibold text-black">
                {currentFile.name}
                <span className="ml-2 text-xs font-normal text-[#F28C45]">
                  ● {currentFile.language}
                </span>
              </p>
              <p className="font-mono text-[10px] text-[#896953]">
                {currentFile.path}
              </p>
            </div>

            <Copy size={20} className="ml-2 text-black" />
          </button>
        </div>

        {error && (
          <p className="mb-6 rounded-lg bg-[#F5D5D0] px-4 py-3 font-mono text-sm text-[#8A2C1F]">
            {error}
          </p>
        )}

        {/* Main Content */}
        <div className="grid grid-cols-1 items-start gap-7 lg:grid-cols-[minmax(0,1.9fr)_minmax(340px,1fr)]">

          {/* Code Viewer */}
          <section className="min-w-0 overflow-hidden rounded-xl bg-white shadow-sm">

            {/* Editor Header */}
            <div className="flex flex-wrap items-center justify-between gap-2 bg-[#EEE9E5] px-4 py-3">
              <div className="flex items-center gap-3">
                <div className="flex gap-1">
                  <span className="h-2.5 w-2.5 rounded-full bg-[#896953]" />
                  <span className="h-2.5 w-2.5 rounded-full bg-[#896953]" />
                  <span className="h-2.5 w-2.5 rounded-full bg-[#896953]" />
                </div>

                <span className="font-mono text-[11px] text-black">
                  Lines {firstLine}–{lastLine}
                  {" "}• Context: {currentFile.context}
                </span>
              </div>

              <span className="flex items-center gap-1 rounded bg-[#896953] px-2 py-1 font-mono text-[10px] text-white">
                {isSwitching && <RefreshCw size={10} className="animate-spin" />}
                ● Highlighted
              </span>
            </div>

            {/* Code Lines */}
            <div className="min-h-[480px] overflow-x-auto px-4 py-2 md:px-5">
              <div className="min-w-[650px]">
                {currentFile.code.map((line) => (
                  <div
                    key={line.number}
                    className={`flex min-h-[29px] items-start ${
                      line.highlighted
                        ? "rounded-sm bg-[#FFF0E5]"
                        : ""
                    }`}
                  >
                    <span
                      className={`w-10 shrink-0 select-none pr-3 text-right font-serif text-sm ${
                        line.highlighted ? "text-[#F28C45]" : "text-[#999999]"
                      }`}
                    >
                      {line.number}
                    </span>

                    <pre
                      className={`whitespace-pre font-serif text-[13px] leading-[29px] md:text-sm ${
                        line.highlighted
                          ? "text-[#A65A29]"
                          : "text-[#555555]"
                      } ${line.matched ? "font-semibold" : ""}`}
                    >
                      {line.content}
                    </pre>
                  </div>
                ))}
              </div>
            </div>

            {/* Editor Footer */}
            <div className="flex flex-wrap items-center justify-between gap-3 bg-[#EEE9E5] px-4 py-4 font-mono text-[11px] text-black">
              <span>UTF-8&nbsp;&nbsp; {currentFile.language}&nbsp;&nbsp; {currentFile.lines} lines</span>

              <span className="flex items-center gap-2">
                <span className="h-2 w-2 rounded-full bg-[#F28C45]" />
                Bold lines contain matched terms
              </span>
            </div>
          </section>

          {/* Impact Context */}
          <aside className="rounded-xl bg-white p-4 shadow-sm md:p-5">
            <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-2xl font-semibold text-[#222222]">
                Impact Context
              </h2>

              <span className="rounded-full bg-[#F5DFCE] px-3 py-1 font-mono text-xs text-[#896953]">
                {currentFile.alignment.relevance}% Relevance
              </span>
            </div>

            {/* BPMN Activity */}
            <div className="mb-4 rounded-lg bg-[#F5F2F0] p-3">
              <p className="mb-2 font-mono text-xs text-[#5F493B]">
                BPMN {activity.type ?? "Activity"} Node
              </p>

              <p className="flex items-center gap-2 text-sm font-semibold text-black">
                <CheckCircle2 size={16} className="shrink-0 text-[#B45B17]" />
                {activity.title}
              </p>

              {activity.previous_title && (
                <p className="mt-1 font-mono text-[11px] text-[#896953]">
                  Previously: {activity.previous_title}
                </p>
              )}

              <div className="mt-5 flex justify-between gap-3 font-mono text-xs">
                <div>
                  <p className="mb-1 text-[#5F493B]">Change Type</p>
                  <span
                    className={`rounded px-2 py-1 ${
                      STATUS_STYLES[activity.status] ?? STATUS_STYLES.Modified
                    }`}
                  >
                    {activity.status}
                  </span>
                </div>

                {changeDetail && (
                  <div className="min-w-0 text-right">
                    <p className="mb-1 text-[#5F493B]">{changeDetail.label}</p>
                    <p className="break-words font-semibold text-[#A65A29]">
                      {changeDetail.before || "—"} → {changeDetail.after || "—"}
                    </p>
                  </div>
                )}
              </div>
            </div>

            {/* Retrieval Explanation */}
            <div className="mb-4">
              <h3 className="mb-2 font-mono text-sm font-semibold text-black">
                Retrieval Explanation
              </h3>

              <p className="font-mono text-[13px] leading-6 text-[#5F493B]">
                {currentFile.retrieval_explanation}
              </p>
            </div>

            {/* Semantic Alignment */}
            <div className="mb-4 rounded-lg bg-[#F5F2F0] p-3">
              <div className="mb-2 flex items-center justify-between gap-2">
                <p className="font-mono text-xs text-[#5F493B]">
                  Semantic Vector Alignment
                </p>

                <span className="font-mono text-xs text-[#C46B25]">
                  {alignment.toFixed(3)} / 1.00
                </span>
              </div>

              <div className="h-2 overflow-hidden rounded-full bg-[#E8D9CE]">
                <div
                  className="h-full rounded-full bg-[#F28C45]"
                  style={{ width: `${Math.round(alignment * 1000) / 10}%` }}
                />
              </div>

              <p className="mt-2 font-mono text-[10px] text-[#896953]">
                cosine {currentFile.alignment.similarity.toFixed(2)} · semantic{" "}
                {currentFile.alignment.semantic.toFixed(2)} · keyword{" "}
                {currentFile.alignment.lexical.toFixed(2)}
              </p>

              <div className="mt-3 flex flex-wrap justify-between gap-2 font-mono text-[10px] text-[#896953]">
                {currentFile.token && <span>Token: &quot;{currentFile.token}&quot;</span>}
                <span>Symbol: {currentFile.symbol}</span>
              </div>
            </div>

            {/* Recommended Action */}
            <div className="rounded-lg bg-[#F0EEEE] p-3">
              <div className="flex items-start gap-3">
                <Info size={18} className="mt-0.5 shrink-0 text-[#B45B17]" />

                <div>
                  <h3 className="mb-2 font-mono text-sm font-semibold text-black">
                    Recommended Action
                  </h3>

                  <p className="font-mono text-xs leading-[1.6] text-[#5F493B]">
                    {currentFile.recommended_action}
                  </p>
                </div>
              </div>
            </div>

            {/* Other matched sections in this file */}
            {currentFile.segments.length > 1 && (
              <div className="mt-4">
                <h3 className="mb-2 font-mono text-sm font-semibold text-black">
                  Matched Sections ({currentFile.segments.length})
                </h3>

                <div className="flex flex-col gap-2">
                  {currentFile.segments.map((segment) => {
                    const active = segment.chunk_id === currentFile.primary_match;
                    return (
                      <button
                        key={`${segment.chunk_id}-${segment.change_id}`}
                        onClick={() => showSegment(segment.chunk_id)}
                        disabled={isSwitching}
                        className={`rounded-lg border px-3 py-2 text-left font-mono text-[11px] transition ${
                          active
                            ? "border-[#F28C45] bg-[#FFF1E6]"
                            : "border-[#E5D6CA] hover:bg-[#FFF8F2]"
                        }`}
                      >
                        <span className="flex justify-between gap-2">
                          <span className="truncate font-semibold text-black">
                            {segment.qualified_name}
                          </span>
                          <span className="shrink-0 text-[#C46B25]">{segment.relevance}%</span>
                        </span>
                        <span className="block truncate text-[#896953]">
                          {segment.change_status}: {segment.change_title} · lines{" "}
                          {segment.start_line}–{segment.end_line}
                        </span>
                      </button>
                    );
                  })}
                </div>
              </div>
            )}

            {/* Copy Code */}
            <button
              onClick={copyCode}
              className="mt-4 flex w-full items-center justify-center gap-2 rounded-lg border border-[#E5D6CA] px-4 py-2.5 font-mono text-xs text-[#896953] transition hover:bg-[#FFF1E6]"
            >
              <Copy size={15} />
              {copied ? "Code Copied!" : "Copy Code Section"}
            </button>
          </aside>
        </div>

        {/* Back Button */}
        <Link
          href={`/analysis?run=${encodeURIComponent(runId)}`}
          className="mt-10 inline-flex items-center gap-3 font-mono text-base text-black transition hover:text-[#F28C45]"
        >
          <ArrowLeft size={20} />
          Back to Analysis Results
        </Link>
      </div>
    </main>
  );
}

function PageState({ status, error }: { status: Status; error: string }) {
  return (
    <main className="min-h-screen bg-[#FFF1E6] px-5 py-8 md:px-10">
      <div className="mx-auto flex max-w-[1400px] flex-col items-center gap-4 py-24 text-center">
        {status === "loading" && (
          <>
            <RefreshCw size={28} className="animate-spin text-[#F28C45]" />
            <p className="font-mono text-sm text-[#896953]">Loading code detail...</p>
          </>
        )}

        {status === "empty" && (
          <>
            <h1 className="font-mono text-2xl font-bold text-black">Nothing to inspect yet</h1>
            <p className="font-mono text-sm text-[#896953]">
              Run an analysis first, then choose View Code on an affected file.
            </p>
          </>
        )}

        {status === "error" && (
          <>
            <h1 className="font-mono text-2xl font-bold text-black">Could not load code detail</h1>
            <p className="max-w-[640px] font-mono text-sm text-[#8A2C1F]">{error}</p>
          </>
        )}

        {status !== "loading" && (
          <Link
            href="/analysis"
            className="mt-2 inline-flex items-center gap-2 rounded-lg bg-[#F28C45] px-5 py-3 font-mono text-sm text-white transition hover:bg-[#E77C32]"
          >
            <ArrowLeft size={18} />
            Back to Analysis Results
          </Link>
        )}
      </div>
    </main>
  );
}
